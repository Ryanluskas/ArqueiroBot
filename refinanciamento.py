"""Motor financeiro compartilhado pelo Arqueiro e pelo adaptador da Allana."""

import re
from dataclasses import dataclass, fields
from decimal import Context, Decimal, ROUND_HALF_UP, localcontext
from types import MappingProxyType
from typing import Mapping


VERSAO_CALCULO = "refin-120-144-v1"
COEFICIENTES = MappingProxyType({120: Decimal("0.01800"), 144: Decimal("0.01650")})
TAXA_IMPLICITA_MENSAL = MappingProxyType({120: Decimal("1.50"), 144: Decimal("1.44")})
LIMITE_MARGEM_NEGATIVA = Decimal("50.00")
PRAZOS = tuple(COEFICIENTES)
CENTAVO = Decimal("0.01")
ZERO = Decimal("0.00")
_CONTEXTO = Context(prec=50, rounding=ROUND_HALF_UP)
_BR = re.compile(r"(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?")
_DECIMAL = re.compile(r"\d+(?:\.\d+)?")


def ler_moeda(valor) -> Decimal:
    """Aceita moeda brasileira e números decimais, inclusive os do Excel."""
    if isinstance(valor, (Decimal, int, float)) and not isinstance(valor, bool):
        numero = Decimal(str(valor))
        if numero.is_finite():
            return numero
    elif isinstance(valor, str):
        texto = re.sub(r"\s+", "", valor).replace("−", "-")
        texto = texto.removeprefix("R$")
        sinal = texto[:1] if texto[:1] in ("-", "+") else ""
        texto = texto[len(sinal):].removeprefix("R$")
        if _BR.fullmatch(texto) and ("," in texto or "." in texto):
            return Decimal(sinal + texto.replace(".", "").replace(",", "."))
        if _DECIMAL.fullmatch(texto):
            return Decimal(sinal + texto)
    raise ValueError("valor monetário ausente ou inválido")


def margem_excede_limite(margem, limite: Decimal = LIMITE_MARGEM_NEGATIVA) -> bool:
    """Retorna True quando a margem é negativa além do limite operacional permitido."""
    valor = ler_moeda(margem)
    return valor < -abs(limite)


def _centavos(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO) or ZERO


def _validar_prazo(prazo: int) -> None:
    if type(prazo) is not int or prazo not in COEFICIENTES:
        raise ValueError(f"Prazo não suportado: {prazo!r}. Use 120 ou 144 parcelas.")


def _prazos_confirmados(prazos) -> frozenset[int] | None:
    if prazos is None:
        return None
    confirmados = tuple(prazos)
    for prazo in confirmados:
        _validar_prazo(prazo)
    return frozenset(confirmados)


@dataclass(frozen=True)
class DecisaoContrato:
    ordem: int
    contrato: str
    incluido: bool
    motivo: str
    liberacao_individual: Decimal | None = None


@dataclass(frozen=True)
class Simulacao:
    prazo: int
    coeficiente: Decimal
    elegibilidade: str
    situacao: str
    contratos: tuple[DecisaoContrato, ...]
    ajuste_margem: Decimal | None = None
    soma_parcelas: Decimal | None = None
    soma_saldos: Decimal | None = None
    parcela_disponivel: Decimal | None = None
    liberacao: Decimal | None = None
    regra: str = ""
    cliente: Decimal | None = None
    empresa: Decimal | None = None
    comissao: Decimal | None = None
    empresa_liquida: Decimal | None = None

    def dados(self) -> dict:
        dados = _serializar(self)
        dados["contratos"] = [_serializar(contrato) for contrato in self.contratos]
        return dados


def _serializar(registro) -> dict:
    dados = {}
    for campo in fields(registro):
        valor = getattr(registro, campo.name)
        dados[campo.name] = format(valor, "f") if isinstance(valor, Decimal) else valor
    return dados


def _operacao(contratos, margem, prazo, confirmados, selecao_automatica,
              limite_margem_negativa: Decimal | None = None) -> Simulacao:
    coeficiente = COEFICIENTES[prazo]
    decisoes = []
    soma_parcelas = soma_saldos = ZERO
    confirmou_inclusoes = []
    incompleto = False
    for indice, contrato in enumerate(contratos, 1):
        contrato = contrato if isinstance(contrato, Mapping) else {}
        identificador = str(contrato.get("contrato") or f"Contrato {indice}")
        prazos_contrato = _prazos_confirmados(contrato.get("prazos_elegiveis"))
        prazos_banco = prazos_contrato if prazos_contrato is not None else confirmados
        indisponivel = (confirmados is not None and prazo not in confirmados
                        or prazos_banco is not None and prazo not in prazos_banco)
        if indisponivel:
            decisoes.append(DecisaoContrato(indice, identificador, False, "prazo_indisponivel"))
            continue
        try:
            parcela = ler_moeda(contrato.get("valor_parcela"))
            saldo = ler_moeda(contrato.get("saldo_devedor"))
            if parcela <= ZERO or saldo < ZERO:
                raise ValueError("parcela ou saldo inválido")
        except ValueError:
            decisoes.append(DecisaoContrato(indice, identificador, False, "dados_incompletos"))
            incompleto = True
            continue
        individual = (parcela / coeficiente) - saldo
        incluido = not selecao_automatica or individual >= ZERO
        motivo = ("liberacao_individual_negativa" if not incluido else
                  "selecao_automatica" if selecao_automatica else "selecao_explicita")
        decisoes.append(DecisaoContrato(indice, identificador, incluido, motivo, _centavos(individual)))
        if incluido:
            confirmou_inclusoes.append(prazos_banco is not None)
            soma_parcelas += parcela
            soma_saldos += saldo

    if (confirmados is not None and prazo not in confirmados
            or decisoes and all(d.motivo == "prazo_indisponivel" for d in decisoes)):
        return Simulacao(prazo, coeficiente, "indisponivel", "indisponivel", tuple(decisoes))
    elegibilidade = "confirmada" if (all(confirmou_inclusoes) and confirmou_inclusoes
                    or not confirmou_inclusoes and confirmados is not None) else "pendente"
    base = dict(prazo=prazo, coeficiente=coeficiente, elegibilidade=elegibilidade,
                contratos=tuple(decisoes))
    if not decisoes:
        return Simulacao(**base, situacao="sem_contratos")
    try:
        ajuste = abs(min(ler_moeda(margem), ZERO))
    except ValueError:
        return Simulacao(**base, situacao="dados_incompletos")
    base["ajuste_margem"] = _centavos(ajuste)
    if incompleto:
        return Simulacao(**base, situacao="dados_incompletos")
    if not confirmou_inclusoes:
        return Simulacao(**base, situacao="sem_liberacao")

    disponivel = soma_parcelas - ajuste
    total = _centavos((disponivel / coeficiente) - soma_saldos)
    base.update(soma_parcelas=_centavos(soma_parcelas), soma_saldos=_centavos(soma_saldos),
                parcela_disponivel=_centavos(disponivel), liberacao=total)
    if limite_margem_negativa is not None and ajuste > abs(limite_margem_negativa):
        return Simulacao(**base, situacao="margem_insuficiente")
    if disponivel <= ZERO:
        return Simulacao(**base, situacao="parcela_insuficiente")
    if total <= ZERO:
        return Simulacao(**base, situacao="sem_liberacao")

    regra_50 = total >= Decimal("8000.00")
    cliente = _centavos(total * (Decimal("0.50") if regra_50 else Decimal("0.62")))
    empresa = total - cliente
    comissao = _centavos(empresa * (Decimal("0.37") if regra_50 else Decimal("0.15")))
    return Simulacao(**base, situacao="viavel", regra="50" if regra_50 else "38",
                     cliente=cliente, empresa=empresa, comissao=comissao,
                     empresa_liquida=empresa - comissao)


def simular_refinanciamento(contratos, margem, prazo: int, *, prazos_elegiveis=None,
                           selecao_automatica: bool = True,
                           limite_margem_negativa: Decimal | None = None) -> Simulacao:
    """Simula o prazo da nova operação. Uma seleção explícita conserva perdas."""
    _validar_prazo(prazo)
    with localcontext(_CONTEXTO):
        return _operacao(contratos, margem, prazo, _prazos_confirmados(prazos_elegiveis),
                         selecao_automatica, limite_margem_negativa=limite_margem_negativa)


def comparar_refinanciamento(contratos, margem, *, prazos_elegiveis=None,
                             limite_margem_negativa: Decimal | None = None) -> dict:
    """Compara prazos e só indica oportunidade com elegibilidade confirmada."""
    contratos = tuple(contratos or ())
    confirmados = _prazos_confirmados(prazos_elegiveis)
    with localcontext(_CONTEXTO):
        simulacoes = [
            _operacao(contratos, margem, prazo, confirmados, True,
                      limite_margem_negativa=limite_margem_negativa)
            for prazo in PRAZOS
        ]
        curta, longa = simulacoes
        # Mantém a ordem comercial explícita, mesmo se a modalidade longa liberar mais.
        principal = next((s.prazo for s in simulacoes
                          if s.elegibilidade == "confirmada" and s.situacao == "viavel"), None)
        diferenca = (format(longa.liberacao - curta.liberacao, ".2f")
                     if curta.liberacao is not None and longa.liberacao is not None else None)
    return {"versao": VERSAO_CALCULO, "prazo_principal": principal,
            "simulacoes": {str(s.prazo): s.dados() for s in simulacoes}, "diferenca": diferenca}


def status_oportunidade(comparacao: dict) -> str:
    if comparacao["prazo_principal"] is not None:
        return "Sim"
    if any(s["situacao"] in ("viavel", "dados_incompletos")
           for s in comparacao["simulacoes"].values()):
        return "Pendente"
    return "Não"

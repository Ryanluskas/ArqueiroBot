"""Motor de análise de qualidade, classificação comercial, reconstrução e métricas do ArqueiroBot."""

from __future__ import annotations

import json
import math
import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Mapping

import pandas as pd

from refinanciamento import (
    COEFICIENTES,
    LIMITE_MARGEM_NEGATIVA,
    TAXA_IMPLICITA_MENSAL,
    VERSAO_CALCULO,
    ZERO,
    comparar_refinanciamento,
    ler_moeda,
    margem_excede_limite,
)

STATUS_OP_AGUARDANDO = "Aguardando"
STATUS_OP_COM_OPORTUNIDADE = "Com oportunidade"
STATUS_OP_SEM_OPORTUNIDADE = "Sem oportunidade"
STATUS_OP_SEM_CONTRATOS = "Sem contratos"
STATUS_OP_MARGEM_INSUFICIENTE = "Margem insuficiente"
STATUS_OP_PENDENTE = "Pendente"
STATUS_OP_ERRO = "Erro"

STATUS_FINAIS_CONCLUIDOS = frozenset({
    STATUS_OP_COM_OPORTUNIDADE,
    STATUS_OP_SEM_OPORTUNIDADE,
    STATUS_OP_SEM_CONTRATOS,
    STATUS_OP_MARGEM_INSUFICIENTE,
})

ORDEM_CLASSIFICACAO = {"S": 0, "A": 1, "B": 2, "C": 3, "Pendente": 4, "—": 5, "": 6}

ALERTAS_LABELS = {
    "taxa_competitiva": "Taxa atual competitiva frente ao novo prazo",
    "proximo_termino": "Contrato próximo do término",
    "alongamento_prazo": "Novo prazo maior que o prazo restante atual",
    "margem_negativa_tolerancia": "Margem negativa dentro do limite operacional (até R$ 50,00)",
    "margem_negativa_excedida": "Margem negativa excede o limite operacional de R$ 50,00",
    "elegibilidade_a_confirmar": "Elegibilidade bancária do prazo pendente de confirmação",
    "dados_qualidade_parciais": "Taxa ou prazo do contrato ausente para análise completa",
    "saldo_ausente": "Saldo devedor ausente ou inválido",
    "parcela_ausente": "Valor da parcela ausente ou inválido",
    "margem_ausente": "Margem livre ausente ou inválida",
    "parcela_insuficiente": "Parcela disponível insuficiente após ajuste de margem",
}

MOTIVOS_ERRO_TECNICO = frozenset({
    "erro_tecnico",
    "erro_portal",
    "timeout_portal",
    "cpf_invalido",
})

MOTIVOS_PENDENTE_CONSULTA = frozenset({
    "formulario_nao_carregado",
    "consulta_incompleta",
    "dados_incompletos",
})

_RE_TAXA = re.compile(r"(\d+(?:[.,]\d+)?)")
_RE_INT = re.compile(r"^\s*(\d+)(?:[.,]0+)?\s*$")
_RE_INDICE_CONTRATO = re.compile(
    r"^(?:Contrato|Valor_Parcela|Saldo_Devedor|Parcelas|Parcelas_Pagas|Taxa)_(\d+)$"
)


def _str_limpa(valor: Any) -> str:
    if valor is None:
        return ""
    try:
        if pd.isna(valor):
            return ""
    except Exception:
        pass
    texto = str(valor).strip()
    if texto.lower() in ("nan", "none", "nat"):
        return ""
    return texto


def ler_moeda_opcional(valor: Any) -> Decimal | None:
    """Converte valor monetário para Decimal ou retorna None se vazio/inválido."""
    texto = _str_limpa(valor)
    if not texto or texto in ("-", "—", "N/A", "n/a"):
        return None
    try:
        return ler_moeda(texto)
    except ValueError:
        return None


def ler_taxa_mensal(valor: Any) -> Decimal | None:
    """Extrai taxa percentual mensal (ex.: '1,77% a.m' -> Decimal('1.77'))."""
    texto = _str_limpa(valor)
    if not texto:
        return None
    m = _RE_TAXA.search(texto)
    if not m:
        return None
    try:
        taxa = Decimal(m.group(1).replace(",", "."))
    except Exception:
        return None
    if not taxa.is_finite() or taxa <= ZERO or taxa >= Decimal("50"):
        return None
    return taxa.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def ler_inteiro_opcional(valor: Any) -> int | None:
    """Converte string/número inteiro não negativo ou retorna None."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor if valor >= 0 else None
    texto = _str_limpa(valor)
    if not texto:
        return None
    m = _RE_INT.match(texto)
    if not m:
        return None
    num = int(m.group(1))
    return num if num >= 0 else None


def formatar_moeda_br(valor: Any, *, vazio: str = "—") -> str:
    """Formata Decimal ou string numérica no padrão brasileiro 'R$ 1.234,56'."""
    dec = valor if isinstance(valor, Decimal) else ler_moeda_opcional(valor)
    if dec is None or not dec.is_finite():
        return vazio
    q = dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sinal = "-" if q < ZERO else ""
    abs_q = abs(q)
    inteiro, frac = f"{abs_q:.2f}".split(".")
    grupos = []
    while len(inteiro) > 3:
        grupos.append(inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.append(inteiro)
    return f"{sinal}R$ {'.'.join(reversed(grupos))},{frac}"


def formatar_decimal_br(valor: Decimal | None, casas: int = 2, *, vazio: str = "—") -> str:
    if valor is None or not valor.is_finite():
        return vazio
    fmt = f"{{:.{casas}f}}".format(valor)
    return fmt.replace(".", ",")


def _indices_contratos_linha(row: Mapping[str, Any]) -> list[int]:
    indices = set()
    for chave in row.keys():
        m = _RE_INDICE_CONTRATO.match(str(chave))
        if m:
            indices.add(int(m.group(1)))
    return sorted(indices)


def extrair_contratos_linha(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Extrai e normaliza todos os contratos encontrados em uma linha da base."""
    contratos: list[dict[str, Any]] = []
    for indice in _indices_contratos_linha(row):
        cod = _str_limpa(row.get(f"Contrato_{indice}", ""))
        parcelas_raw = _str_limpa(row.get(f"Parcelas_{indice}", ""))
        pagas_raw = _str_limpa(row.get(f"Parcelas_Pagas_{indice}", ""))
        parcela_raw = _str_limpa(row.get(f"Valor_Parcela_{indice}", ""))
        taxa_raw = _str_limpa(row.get(f"Taxa_{indice}", ""))
        saldo_raw = _str_limpa(row.get(f"Saldo_Devedor_{indice}", ""))

        if not any((cod, parcelas_raw, pagas_raw, parcela_raw, taxa_raw, saldo_raw)):
            continue

        parcelas_int = ler_inteiro_opcional(parcelas_raw)
        pagas_int = ler_inteiro_opcional(pagas_raw)
        restantes_int = (
            max(parcelas_int - pagas_int, 0)
            if parcelas_int is not None and pagas_int is not None
            else None
        )
        parcela_dec = ler_moeda_opcional(parcela_raw)
        saldo_dec = ler_moeda_opcional(saldo_raw)
        taxa_dec = ler_taxa_mensal(taxa_raw)

        dados_completos = (
            parcela_dec is not None
            and parcela_dec > ZERO
            and saldo_dec is not None
            and saldo_dec >= ZERO
        )

        contratos.append({
            "ordem": indice,
            "contrato": cod or f"Contrato {indice}",
            "parcelas": parcelas_raw,
            "parcelas_pagas": pagas_raw,
            "parcelas_int": parcelas_int,
            "parcelas_pagas_int": pagas_int,
            "parcelas_restantes": restantes_int,
            "valor_parcela": parcela_raw,
            "parcela_dec": parcela_dec,
            "taxa": taxa_raw,
            "taxa_dec": taxa_dec,
            "saldo_devedor": saldo_raw,
            "saldo_dec": saldo_dec,
            "dados_completos": dados_completos,
        })
    return contratos


def _parse_decisoes_json(raw: Any) -> dict[int, dict[str, Any]]:
    texto = _str_limpa(raw)
    if not texto:
        return {}
    try:
        itens = json.loads(texto)
    except Exception:
        return {}
    mapa: dict[int, dict[str, Any]] = {}
    if isinstance(itens, list):
        for item in itens:
            if isinstance(item, dict) and "ordem" in item:
                try:
                    mapa[int(item["ordem"])] = item
                except Exception:
                    continue
    return mapa


def _contrato_proximo_termino(orig: int | None, pagas: int | None, rest: int | None) -> bool:
    if rest is None:
        return False
    if rest <= 24:
        return True
    if orig is not None and orig > 0 and pagas is not None:
        if (pagas / orig) >= 0.75 and rest <= 36:
            return True
    return False


def _media_ponderada(pares: list[tuple[Decimal, Decimal]]) -> Decimal | None:
    if not pares:
        return None
    pesos_validos = [(v, p) for v, p in pares if p > ZERO]
    if pesos_validos:
        soma_peso = sum(p for _, p in pesos_validos)
        soma_vp = sum(v * p for v, p in pesos_validos)
        return soma_vp / soma_peso
    return sum(v for v, _ in pares) / Decimal(len(pares))


def _avaliar_qualidade(
    contratos: list[dict[str, Any]],
    margem_dec: Decimal | None,
    comparacao: dict[str, Any] | None,
    prazo_ref: int | None,
    status_operacional: str,
) -> dict[str, Any]:
    """Classifica qualidade S/A/B/C/Pendente/— e calcula score de vantagem (0-100)."""
    alertas: list[str] = []

    if margem_dec is not None:
        if margem_dec < -LIMITE_MARGEM_NEGATIVA:
            alertas.append("margem_negativa_excedida")
        elif margem_dec < ZERO:
            alertas.append("margem_negativa_tolerancia")

    if status_operacional != STATUS_OP_COM_OPORTUNIDADE:
        if status_operacional == STATUS_OP_PENDENTE:
            return {
                "classificacao": "Pendente",
                "score_vantagem": 5.0,
                "alertas": alertas or ["dados_qualidade_parciais"],
                "taxa_media": _taxa_media_simples(contratos),
                "parcelas_restantes_min": _min_restantes(contratos),
                "parcelas_restantes_max": _max_restantes(contratos),
                "resumo_classificacao": "Dados insuficientes para validar a simulação.",
            }
        return {
            "classificacao": "—",
            "score_vantagem": 0.0,
            "alertas": alertas,
            "taxa_media": _taxa_media_simples(contratos),
            "parcelas_restantes_min": _min_restantes(contratos),
            "parcelas_restantes_max": _max_restantes(contratos),
            "resumo_classificacao": f"Sem classificação de oportunidade ({status_operacional}).",
        }

    # Seleciona contratos incluídos no prazo de referência (ou todos se não houver mapa)
    sim_ref = (comparacao or {}).get("simulacoes", {}).get(str(prazo_ref), {}) if prazo_ref else {}
    ordens_incluidas = {
        int(c["ordem"])
        for c in sim_ref.get("contratos", ())
        if isinstance(c, dict) and c.get("incluido")
    }
    contratos_ref = [c for c in contratos if not ordens_incluidas or c["ordem"] in ordens_incluidas]
    if not contratos_ref:
        contratos_ref = list(contratos)

    if sim_ref.get("elegibilidade") == "pendente":
        alertas.append("elegibilidade_a_confirmar")

    taxa_ref = TAXA_IMPLICITA_MENSAL.get(prazo_ref or 120, Decimal("1.50"))
    liberacao_dec = ler_moeda_opcional(sim_ref.get("liberacao"))

    pares_taxa: list[tuple[Decimal, Decimal]] = []
    pares_rest: list[tuple[Decimal, Decimal]] = []
    proximos_flags: list[bool] = []
    taxas_competitivas = False

    for c in contratos_ref:
        peso = c["parcela_dec"] if (c["parcela_dec"] is not None and c["parcela_dec"] > ZERO) else Decimal("1")
        if c["taxa_dec"] is not None:
            pares_taxa.append((c["taxa_dec"], peso))
            if c["taxa_dec"] <= taxa_ref:
                taxas_competitivas = True
        if c["parcelas_restantes"] is not None:
            pares_rest.append((Decimal(c["parcelas_restantes"]), peso))
        prox = _contrato_proximo_termino(c["parcelas_int"], c["parcelas_pagas_int"], c["parcelas_restantes"])
        proximos_flags.append(prox)

    taxa_media = _media_ponderada(pares_taxa)
    if taxa_media is not None:
        taxa_media = taxa_media.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    rest_pond = _media_ponderada(pares_rest)
    rest_min = _min_restantes(contratos_ref)
    rest_max = _max_restantes(contratos_ref)

    algum_proximo = any(proximos_flags)
    todos_proximos = bool(proximos_flags) and all(proximos_flags)

    if taxas_competitivas:
        alertas.append("taxa_competitiva")
    if algum_proximo:
        alertas.append("proximo_termino")
    if prazo_ref is not None and rest_pond is not None and Decimal(prazo_ref) > rest_pond:
        alertas.append("alongamento_prazo")
    if taxa_media is None or rest_pond is None:
        alertas.append("dados_qualidade_parciais")

    if taxa_media is None or rest_pond is None or liberacao_dec is None or liberacao_dec <= ZERO:
        return {
            "classificacao": "Pendente",
            "score_vantagem": 5.0,
            "alertas": _dedup(alertas),
            "taxa_media": taxa_media,
            "parcelas_restantes_min": rest_min,
            "parcelas_restantes_max": rest_max,
            "resumo_classificacao": "Faltam taxa, prazo restante ou liberação para classificar qualidade.",
        }

    spread = taxa_media - taxa_ref
    alongamento = Decimal(prazo_ref or 120) - rest_pond

    if (
        taxa_media <= taxa_ref
        or todos_proximos
        or rest_pond <= Decimal("24")
        or (liberacao_dec < Decimal("500") and alongamento > Decimal("36"))
    ):
        classif = "C"
        base_score = 10.0
        faixa = 29.0
        motivo = (
            "Baixa vantagem: contrato com taxa competitiva ou próximo do término."
            if (taxa_media <= taxa_ref or todos_proximos or rest_pond <= Decimal("24"))
            else "Baixa vantagem: liberação reduzida frente ao alongamento de prazo."
        )
    elif (
        spread >= Decimal("0.20")
        and rest_pond >= Decimal(prazo_ref or 120)
        and not algum_proximo
        and (liberacao_dec >= Decimal("1000") or spread >= Decimal("0.30"))
    ):
        classif = "S"
        base_score = 80.0
        faixa = 20.0
        motivo = (
            f"Excelente oportunidade: taxa atual ({formatar_decimal_br(taxa_media)}% a.m.) "
            f"permite redução de juros mantendo/reduzindo o prazo restante ({int(rest_pond)}x → {prazo_ref}x)."
        )
    elif (
        (taxa_media >= Decimal("1.75") and rest_pond >= Decimal("48"))
        or (taxa_media >= Decimal("1.60") and rest_pond >= Decimal("96"))
    ):
        classif = "A"
        base_score = 60.0
        faixa = 19.0
        motivo = (
            f"Boa oportunidade: juros elevados ({formatar_decimal_br(taxa_media)}% a.m.) e bom prazo restante "
            f"({int(rest_pond)} parcelas); comparar custo total com {prazo_ref}x."
        )
    else:
        classif = "B"
        base_score = 40.0
        faixa = 19.0
        motivo = (
            f"Oportunidade moderada: libera {formatar_moeda_br(liberacao_dec)} em {prazo_ref}x, "
            f"mas exige análise de taxa ({formatar_decimal_br(taxa_media)}% a.m.) e alongamento de prazo."
        )

    # Pontuação contínua dentro da faixa para ordenar pelos contratos mais vantajosos
    spread_norm = max(0.0, min(float(spread) / 1.0, 1.0))
    prazo_norm = max(0.0, min(float(rest_pond) / float(prazo_ref or 120), 1.2)) / 1.2
    lib_norm = max(0.0, min(math.log10(max(float(liberacao_dec), 1.0)) / 5.0, 1.0))
    bonus = faixa * (0.50 * spread_norm + 0.30 * prazo_norm + 0.20 * lib_norm)
    score = round(base_score + bonus, 2)

    return {
        "classificacao": classif,
        "score_vantagem": score,
        "alertas": _dedup(alertas),
        "taxa_media": taxa_media,
        "parcelas_restantes_min": rest_min,
        "parcelas_restantes_max": rest_max,
        "resumo_classificacao": motivo,
    }


def _dedup(itens: list[str]) -> list[str]:
    vistos = set()
    out = []
    for item in itens:
        if item and item not in vistos:
            vistos.add(item)
            out.append(item)
    return out


def _taxa_media_simples(contratos: list[dict[str, Any]]) -> Decimal | None:
    pares = [
        (c["taxa_dec"], c["parcela_dec"] if (c["parcela_dec"] is not None and c["parcela_dec"] > ZERO) else Decimal("1"))
        for c in contratos
        if c["taxa_dec"] is not None
    ]
    val = _media_ponderada(pares)
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if val is not None else None


def _min_restantes(contratos: list[dict[str, Any]]) -> int | None:
    vals = [c["parcelas_restantes"] for c in contratos if c["parcelas_restantes"] is not None]
    return min(vals) if vals else None


def _max_restantes(contratos: list[dict[str, Any]]) -> int | None:
    vals = [c["parcelas_restantes"] for c in contratos if c["parcelas_restantes"] is not None]
    return max(vals) if vals else None


def _comparacao_da_linha(row: Mapping[str, Any], contratos: list[dict[str, Any]], margem_raw: str) -> dict[str, Any] | None:
    """Reconstrói ou lê a comparação 120x/144x de uma linha."""
    if contratos and all(c["dados_completos"] for c in contratos) and ler_moeda_opcional(margem_raw) is not None:
        # Preserva prazos elegíveis se já estavam confirmados na linha
        confirmados = []
        alguem_indisponivel = False
        for p in (120, 144):
            elig = _str_limpa(row.get(f"Elegibilidade_{p}x", "")).lower()
            if elig == "confirmada":
                confirmados.append(p)
            elif elig == "indisponivel":
                alguem_indisponivel = True
        prazos_eleg = tuple(confirmados) if (confirmados or alguem_indisponivel) else None
        payload_contratos = [
            {
                "contrato": c["contrato"],
                "valor_parcela": c["parcela_dec"],
                "saldo_devedor": c["saldo_dec"],
            }
            for c in contratos
        ]
        return comparar_refinanciamento(payload_contratos, margem_raw, prazos_elegiveis=prazos_eleg)

    # Caso tenha colunas de simulação gravadas mesmo com dados parciais
    if _str_limpa(row.get("Versao_Calculo", "")):
        sims = {}
        for p in (120, 144):
            inc = _parse_decisoes_json(row.get(f"Contratos_Incluidos_{p}x", ""))
            exc = _parse_decisoes_json(row.get(f"Contratos_Excluidos_{p}x", ""))
            decisoes = [v for _, v in sorted({**inc, **exc}.items())]
            sims[str(p)] = {
                "prazo": p,
                "coeficiente": _str_limpa(row.get(f"Coeficiente_{p}x", "")) or str(COEFICIENTES[p]),
                "elegibilidade": _str_limpa(row.get(f"Elegibilidade_{p}x", "")) or "pendente",
                "situacao": _str_limpa(row.get(f"Situacao_{p}x", "")) or "",
                "contratos": decisoes,
                "ajuste_margem": _str_limpa(row.get(f"Ajuste_Margem_{p}x", "")) or None,
                "soma_parcelas": _str_limpa(row.get(f"Soma_Parcelas_{p}x", "")) or None,
                "soma_saldos": _str_limpa(row.get(f"Saldo_Devedor_{p}x", "")) or None,
                "parcela_disponivel": _str_limpa(row.get(f"Parcela_Disponivel_{p}x", "")) or None,
                "liberacao": _str_limpa(row.get(f"Liberacao_{p}x", "")) or None,
                "regra": _str_limpa(row.get(f"Regra_{p}x", "")),
                "cliente": _str_limpa(row.get(f"Liquido_Cliente_{p}x", "")) or None,
                "empresa": _str_limpa(row.get(f"Parte_Empresa_{p}x", "")) or None,
                "comissao": _str_limpa(row.get(f"Comissao_{p}x", "")) or None,
                "empresa_liquida": _str_limpa(row.get(f"Empresa_Liquida_{p}x", "")) or None,
            }
        pp_raw = _str_limpa(row.get("Prazo_Principal", ""))
        pp = int(pp_raw) if pp_raw.isdigit() else None
        return {
            "versao": _str_limpa(row.get("Versao_Calculo", "")),
            "prazo_principal": pp,
            "simulacoes": sims,
            "diferenca": _str_limpa(row.get("Diferenca_144x_120x", "")) or None,
        }
    return None


def analisar_cliente(row: Mapping[str, Any]) -> dict[str, Any]:
    """Analisa uma linha de cliente e devolve diagnóstico operacional, financeiro e qualitativo."""
    nome = _str_limpa(row.get("Nome", "")) or "Lead"
    cpf = _str_limpa(row.get("CPF", ""))
    ddd = _str_limpa(row.get("DDD", ""))
    celular = _str_limpa(row.get("Celular", ""))
    telefone = _str_limpa(row.get("Telefone", ""))
    margem_raw = _str_limpa(row.get("Margem_Livre", ""))
    margem_dec = ler_moeda_opcional(margem_raw)

    versao = _str_limpa(row.get("Versao_Calculo", ""))
    tem_emp = _str_limpa(row.get("Tem_Emprestimo", ""))
    status_res = _str_limpa(row.get("Status_Resultado", ""))
    status_op_salvo = _str_limpa(row.get("Status_Operacional", ""))
    motivo = _str_limpa(row.get("Motivo_Status", ""))
    reducao_legada = ler_moeda_opcional(row.get("Reducao_Total", ""))

    contratos = extrair_contratos_linha(row)
    qtd_contratos = len(contratos)

    # Totais de contratos (nunca trata ausência de saldo/parcela como zero)
    if contratos:
        soma_parcelas_total = (
            sum((c["parcela_dec"] for c in contratos), ZERO)
            if all(c["parcela_dec"] is not None for c in contratos)
            else None
        )
        saldo_devedor_total = (
            sum((c["saldo_dec"] for c in contratos), ZERO)
            if all(c["saldo_dec"] is not None for c in contratos)
            else None
        )
    else:
        soma_parcelas_total = ler_moeda_opcional(row.get("Soma_Parcelas", ""))
        saldo_devedor_total = ler_moeda_opcional(row.get("Saldo_Devedor_Total", ""))

    comparacao = _comparacao_da_linha(row, contratos, margem_raw)
    sim_120 = (comparacao or {}).get("simulacoes", {}).get("120", {})
    sim_144 = (comparacao or {}).get("simulacoes", {}).get("144", {})

    lib_120 = ler_moeda_opcional(sim_120.get("liberacao"))
    lib_144 = ler_moeda_opcional(sim_144.get("liberacao"))
    sit_120 = _str_limpa(sim_120.get("situacao"))
    sit_144 = _str_limpa(sim_144.get("situacao"))

    # Determina status operacional mutuamente exclusivo
    erro_flag = (
        tem_emp in ("Erro", "CPF Inválido")
        or status_res in ("Erro", "CPF Inválido")
        or tem_emp.startswith("Erro")
        or status_res.startswith("Erro")
        or motivo in MOTIVOS_ERRO_TECNICO
    )

    nao_processado = (
        not versao
        and not tem_emp
        and not status_res
        and not status_op_salvo
        and not contratos
        and not margem_raw
        and reducao_legada is None
    )

    alertas_extra: list[str] = []
    if contratos and any(c["saldo_dec"] is None for c in contratos):
        alertas_extra.append("saldo_ausente")
    if contratos and any(c["parcela_dec"] is None or c["parcela_dec"] <= ZERO for c in contratos):
        alertas_extra.append("parcela_ausente")
    if contratos and margem_dec is None:
        alertas_extra.append("margem_ausente")

    if nao_processado:
        status_op = STATUS_OP_AGUARDANDO
    elif erro_flag:
        status_op = STATUS_OP_ERRO
    elif motivo in MOTIVOS_PENDENTE_CONSULTA and not contratos:
        status_op = STATUS_OP_PENDENTE
    elif contratos and (
        any(not c["dados_completos"] for c in contratos)
        or margem_dec is None
        or sit_120 == "dados_incompletos"
        or sit_144 == "dados_incompletos"
    ):
        status_op = STATUS_OP_PENDENTE
    elif not contratos and not versao:
        # Compatibilidade com linhas legadas (ex.: test_refinanciamento com Reducao_Total sem contratos detalhados)
        if tem_emp == "Sim" or (reducao_legada is not None and reducao_legada > ZERO):
            status_op = STATUS_OP_COM_OPORTUNIDADE
        elif tem_emp == "Não":
            status_op = STATUS_OP_SEM_CONTRATOS
        elif tem_emp == "Pendente":
            status_op = STATUS_OP_PENDENTE
        else:
            status_op = STATUS_OP_AGUARDANDO
    elif not contratos:
        status_op = STATUS_OP_SEM_CONTRATOS
    elif margem_dec is not None and margem_excede_limite(margem_dec, LIMITE_MARGEM_NEGATIVA):
        status_op = STATUS_OP_MARGEM_INSUFICIENTE
    elif sit_120 == "parcela_insuficiente" and sit_144 == "parcela_insuficiente":
        status_op = STATUS_OP_MARGEM_INSUFICIENTE
        alertas_extra.append("parcela_insuficiente")
    else:
        viavel_120 = sit_120 == "viavel" and lib_120 is not None and lib_120 > ZERO
        viavel_144 = sit_144 == "viavel" and lib_144 is not None and lib_144 > ZERO
        if viavel_120 or viavel_144:
            status_op = STATUS_OP_COM_OPORTUNIDADE
        else:
            status_op = STATUS_OP_SEM_OPORTUNIDADE

    opp_120 = (
        status_op == STATUS_OP_COM_OPORTUNIDADE
        and sit_120 == "viavel"
        and lib_120 is not None
        and lib_120 > ZERO
    )
    opp_144 = (
        status_op == STATUS_OP_COM_OPORTUNIDADE
        and sit_144 == "viavel"
        and lib_144 is not None
        and lib_144 > ZERO
    )

    prazo_rec = None
    if status_op == STATUS_OP_COM_OPORTUNIDADE:
        pp = (comparacao or {}).get("prazo_principal")
        if pp in (120, 144):
            prazo_rec = pp
        elif opp_120:
            prazo_rec = 120
        elif opp_144:
            prazo_rec = 144

    # Caso legado sem contratos detalhados mas com Reducao_Total > 0
    if status_op == STATUS_OP_COM_OPORTUNIDADE and not contratos:
        qualidade = {
            "classificacao": "Pendente",
            "score_vantagem": 5.0,
            "alertas": ["dados_qualidade_parciais"],
            "taxa_media": None,
            "parcelas_restantes_min": None,
            "parcelas_restantes_max": None,
            "resumo_classificacao": "Registro legado sem detalhamento de contratos.",
        }
    else:
        qualidade = _avaliar_qualidade(contratos, margem_dec, comparacao, prazo_rec, status_op)

    alertas = _dedup(list(qualidade["alertas"]) + alertas_extra)

    # Detalhes por contrato com liberações individuais 120x e 144x
    dec_120 = {
        int(d["ordem"]): d
        for d in sim_120.get("contratos", ())
        if isinstance(d, dict) and "ordem" in d
    }
    dec_144 = {
        int(d["ordem"]): d
        for d in sim_144.get("contratos", ())
        if isinstance(d, dict) and "ordem" in d
    }
    detalhes_contratos: list[dict[str, Any]] = []
    for c in contratos:
        o = c["ordem"]
        d120 = dec_120.get(o, {})
        d144 = dec_144.get(o, {})
        c_alertas = []
        if c["saldo_dec"] is None:
            c_alertas.append("Saldo ausente")
        if c["parcela_dec"] is None or c["parcela_dec"] <= ZERO:
            c_alertas.append("Parcela ausente")
        if c["taxa_dec"] is not None:
            ref_t = TAXA_IMPLICITA_MENSAL.get(prazo_rec or 120, Decimal("1.50"))
            if c["taxa_dec"] <= ref_t:
                c_alertas.append("Taxa competitiva")
        if _contrato_proximo_termino(c["parcelas_int"], c["parcelas_pagas_int"], c["parcelas_restantes"]):
            c_alertas.append("Próximo do término")
        detalhes_contratos.append({
            **c,
            "liberacao_120x": d120.get("liberacao_individual"),
            "incluido_120x": d120.get("incluido"),
            "motivo_120x": d120.get("motivo", ""),
            "liberacao_144x": d144.get("liberacao_individual"),
            "incluido_144x": d144.get("incluido"),
            "motivo_144x": d144.get("motivo", ""),
            "alertas": c_alertas,
        })

    lib_melhor = max(
        [v for v in (lib_120, lib_144, reducao_legada) if v is not None and v > ZERO],
        default=None,
    )

    return {
        "nome": nome,
        "cpf": cpf,
        "ddd": ddd,
        "celular": celular,
        "telefone": telefone,
        "margem_raw": margem_raw,
        "margem_dec": margem_dec,
        "qtd_contratos": qtd_contratos,
        "soma_parcelas_total": soma_parcelas_total,
        "saldo_devedor_total": saldo_devedor_total,
        "liberacao_120x": lib_120,
        "liberacao_144x": lib_144,
        "liberacao_melhor": lib_melhor,
        "situacao_120x": sit_120,
        "situacao_144x": sit_144,
        "oportunidade_120x": opp_120,
        "oportunidade_144x": opp_144,
        "status_operacional": status_op,
        "motivo_status": motivo,
        "classificacao": qualidade["classificacao"],
        "score_vantagem": qualidade["score_vantagem"],
        "alertas": alertas,
        "taxa_media": qualidade["taxa_media"],
        "parcelas_restantes_min": qualidade["parcelas_restantes_min"],
        "parcelas_restantes_max": qualidade["parcelas_restantes_max"],
        "prazo_recomendado": prazo_rec,
        "resumo_classificacao": qualidade["resumo_classificacao"],
        "comparacao": comparacao,
        "contratos": detalhes_contratos,
    }


def analisar_dataframe(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Retorna a lista de análises individuais na ordem do DataFrame."""
    if df is None or df.empty:
        return []
    return [analisar_cliente(row) for _, row in df.fillna("").iterrows()]


def calcular_metricas_lote(df: pd.DataFrame) -> dict[str, Any]:
    """Calcula todos os indicadores operacionais e comerciais sem contagem dupla."""
    analises = analisar_dataframe(df)
    return calcular_metricas_de_analises(analises)


def calcular_metricas_de_analises(analises: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(analises)
    aguardando = 0
    com_oportunidade = 0
    opp_120x = 0
    opp_144x = 0
    sem_oportunidade = 0
    sem_contratos = 0
    margem_insuficiente = 0
    pendentes = 0
    erros = 0
    por_classif = {"S": 0, "A": 0, "B": 0, "C": 0, "Pendente": 0}

    for a in analises:
        st = a["status_operacional"]
        if st == STATUS_OP_AGUARDANDO:
            aguardando += 1
        elif st == STATUS_OP_COM_OPORTUNIDADE:
            com_oportunidade += 1
            if a["oportunidade_120x"]:
                opp_120x += 1
            if a["oportunidade_144x"]:
                opp_144x += 1
        elif st == STATUS_OP_SEM_OPORTUNIDADE:
            sem_oportunidade += 1
        elif st == STATUS_OP_SEM_CONTRATOS:
            sem_contratos += 1
        elif st == STATUS_OP_MARGEM_INSUFICIENTE:
            margem_insuficiente += 1
        elif st == STATUS_OP_PENDENTE:
            pendentes += 1
        elif st == STATUS_OP_ERRO:
            erros += 1

        cl = a["classificacao"]
        if cl in por_classif:
            por_classif[cl] += 1

    processados = total - aguardando
    validos = max(processados - erros - pendentes, 0)
    taxa_sucesso_tecnico = round((validos / processados) * 100, 1) if processados > 0 else None
    taxa_aproveitamento = round((com_oportunidade / validos) * 100, 1) if validos > 0 else None

    return {
        "total": total,
        "processados": processados,
        "aguardando": aguardando,
        "com_oportunidade": com_oportunidade,
        "oportunidade_120x": opp_120x,
        "oportunidade_144x": opp_144x,
        "sem_oportunidade": sem_oportunidade,
        "sem_contratos": sem_contratos,
        "margem_insuficiente": margem_insuficiente,
        "pendentes": pendentes,
        "erros": erros,
        "validos": validos,
        "taxa_sucesso_tecnico": taxa_sucesso_tecnico,
        "taxa_aproveitamento": taxa_aproveitamento,
        "por_classificacao": por_classif,
    }


def colunas_simulacao_para_df(comparacao: dict[str, Any]) -> dict[str, str]:
    """Serializa a comparação 120x/144x no esquema tabular plano do projeto."""
    colunas = {
        "Versao_Calculo": comparacao["versao"],
        "Prazo_Principal": comparacao["prazo_principal"] or "",
        "Diferenca_144x_120x": comparacao["diferenca"],
    }
    campos = {
        "elegibilidade": "Elegibilidade",
        "situacao": "Situacao",
        "coeficiente": "Coeficiente",
        "liberacao": "Liberacao",
        "cliente": "Liquido_Cliente",
        "empresa": "Parte_Empresa",
        "empresa_liquida": "Empresa_Liquida",
        "comissao": "Comissao",
        "regra": "Regra",
        "ajuste_margem": "Ajuste_Margem",
        "soma_parcelas": "Soma_Parcelas",
        "soma_saldos": "Saldo_Devedor",
        "parcela_disponivel": "Parcela_Disponivel",
    }
    for prazo, simulacao in comparacao["simulacoes"].items():
        for campo, coluna in campos.items():
            colunas[f"{coluna}_{prazo}x"] = simulacao[campo]
        for incluido, coluna in ((True, "Incluidos"), (False, "Excluidos")):
            decisoes = [c for c in simulacao["contratos"] if c["incluido"] == incluido]
            colunas[f"Contratos_{coluna}_{prazo}x"] = json.dumps(decisoes, ensure_ascii=False)
    return {coluna: "" if valor is None else str(valor) for coluna, valor in colunas.items()}


def enriquecer_linha_df(df: pd.DataFrame, idx: Any, *, recalcular_simulacao: bool = True) -> dict[str, Any]:
    """Atualiza na linha do DataFrame todas as colunas analíticas e totais financeiros."""
    row = df.loc[idx].to_dict()
    analise = analisar_cliente(row)

    if recalcular_simulacao and analise["comparacao"] is not None and analise["contratos"]:
        comp = analise["comparacao"]
        for coluna, valor in colunas_simulacao_para_df(comp).items():
            if coluna not in df.columns:
                df[coluna] = ""
            df.at[idx, coluna] = valor

    # Soma_Parcelas e Saldo_Devedor_Total refletem os contratos extraídos (sem nunca zerar ausência)
    soma_parc_str = (
        format(analise["soma_parcelas_total"], ".2f")
        if analise["soma_parcelas_total"] is not None
        else ""
    )
    saldo_tot_str = (
        format(analise["saldo_devedor_total"], ".2f")
        if analise["saldo_devedor_total"] is not None
        else ""
    )

    atualizacoes = {
        "Soma_Parcelas": soma_parc_str,
        "Saldo_Devedor_Total": saldo_tot_str,
        "Qtd_Contratos": str(analise["qtd_contratos"]) if analise["qtd_contratos"] > 0 else (
            "0" if analise["status_operacional"] == STATUS_OP_SEM_CONTRATOS else ""
        ),
        "Taxa_Media": format(analise["taxa_media"], ".2f") if analise["taxa_media"] is not None else "",
        "Parcelas_Restantes_Min": (
            str(analise["parcelas_restantes_min"])
            if analise["parcelas_restantes_min"] is not None
            else ""
        ),
        "Parcelas_Restantes_Max": (
            str(analise["parcelas_restantes_max"])
            if analise["parcelas_restantes_max"] is not None
            else ""
        ),
        "Status_Operacional": analise["status_operacional"],
        "Classificacao": analise["classificacao"] if analise["status_operacional"] != STATUS_OP_AGUARDANDO else "",
        "Score_Vantagem": (
            f"{analise['score_vantagem']:.2f}"
            if analise["status_operacional"] != STATUS_OP_AGUARDANDO
            else ""
        ),
        "Alertas_Qualidade": "; ".join(analise["alertas"]),
        "Prazo_Recomendado": str(analise["prazo_recomendado"]) if analise["prazo_recomendado"] else "",
    }
    if not _str_limpa(row.get("Motivo_Status", "")) and analise["motivo_status"]:
        atualizacoes["Motivo_Status"] = analise["motivo_status"]

    for coluna, valor in atualizacoes.items():
        if coluna not in df.columns:
            df[coluna] = ""
        df.at[idx, coluna] = valor

    return analise


def reconstruir_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Reconstrói não destrutivamente totais, classificações e métricas de uma base existente."""
    if df is None:
        return pd.DataFrame(), calcular_metricas_de_analises([])

    out = df.copy().fillna("")
    analises: list[dict[str, Any]] = []
    for idx in out.index:
        analise = enriquecer_linha_df(out, idx, recalcular_simulacao=True)
        analises.append(analise)
    return out, calcular_metricas_de_analises(analises)


def linha_ja_finalizada(row: Mapping[str, Any], *, modo: str = "continuar") -> bool:
    """Define se a linha deve ser pulada no processamento conforme o modo."""
    analise = analisar_cliente(row)
    st = analise["status_operacional"]
    if modo == "reprocessar_falhas":
        # Reprocessa exclusivamente erros e pendentes (dados incompletos / falha de consulta)
        return st not in (STATUS_OP_ERRO, STATUS_OP_PENDENTE)

    # Modo continuar: pula tudo que já foi finalizado com sucesso técnico
    if st in STATUS_FINAIS_CONCLUIDOS:
        return True
    # Preserva registros pendentes apenas de elegibilidade bancária (cálculo completo em ambos os prazos)
    tem_emp = _str_limpa(row.get("Tem_Emprestimo", ""))
    if tem_emp == "Pendente" and st == STATUS_OP_COM_OPORTUNIDADE:
        return True
    return False

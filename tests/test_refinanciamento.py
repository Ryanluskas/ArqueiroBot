from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, localcontext

import pandas as pd
import pytest

import bot
from refinanciamento import comparar_refinanciamento, ler_moeda, simular_refinanciamento, status_oportunidade


def contrato(parcela, saldo, nome="Contrato Teste", **dados):
    return dict(contrato=nome, valor_parcela=parcela, saldo_devedor=saldo, parcelas="72", **dados)


CONTRATOS = (
    contrato("R$ 1.268,49", "R$ 51.231,79", "9***05"),
    contrato("326,70", "13.992,36", "6***10"),
)


@pytest.mark.parametrize("indice,prazo,esperado", [(0, 120, "19239.88"), (1, 120, "4157.64"), (1, 144, "5807.64")])
def test_exemplos_oficiais_individuais(indice, prazo, esperado):
    resultado = simular_refinanciamento([CONTRATOS[indice]], 0, prazo)
    assert resultado.liberacao == Decimal(esperado)


@pytest.mark.parametrize("margem", [0, "R$ 30,00", "0,00"])
def test_consolidacao_oficial_com_margem_positiva_ou_zero(margem):
    comparacao = comparar_refinanciamento(CONTRATOS, margem, prazos_elegiveis=[120, 144])
    assert comparacao["simulacoes"]["120"]["liberacao"] == "23397.52"
    assert comparacao["simulacoes"]["144"]["liberacao"] == "31454.03"
    assert comparacao["simulacoes"]["120"]["ajuste_margem"] == "0.00"
    assert comparacao["diferenca"] == "8056.51"
    assert comparacao["prazo_principal"] == 120


def test_margem_negativa_aplicada_uma_vez():
    resultado = simular_refinanciamento(CONTRATOS, "-R$ 80,27", 120)
    assert resultado.ajuste_margem == Decimal("80.27")
    assert resultado.parcela_disponivel == Decimal("1514.92")
    assert resultado.soma_saldos == Decimal("65224.15")
    assert resultado.liberacao == Decimal("18938.07")
    assert (resultado.cliente, resultado.empresa, resultado.comissao) == tuple(
        map(Decimal, ["9469.04", "9469.03", "3503.54"])
    )


def test_margem_determina_regra_depois_da_consolidacao():
    ambos = [contrato("153.00", "4000.00"), contrato("153.00", "4000.00")]
    assert simular_refinanciamento(ambos, 0, 120).regra == "50"
    assert simular_refinanciamento(ambos, "-18.01", 120).regra == "38"


def test_negativo_reavaliado_e_mantido_quando_selecao_explicita():
    muda = contrato(180, 10500, "Muda de sinal")
    perde = contrato(180, 12000, "Negativo em ambos")
    contratos = [CONTRATOS[1], muda, perde]
    curta = simular_refinanciamento(contratos, 0, 120)
    longa = simular_refinanciamento(contratos, 0, 144)
    explicita = simular_refinanciamento(contratos, 0, 120, selecao_automatica=False)
    assert [c.incluido for c in curta.contratos] == [True, False, False]
    assert [c.incluido for c in longa.contratos] == [True, True, False]
    assert curta.contratos[1].motivo == "liberacao_individual_negativa"
    assert curta.contratos[1].liberacao_individual == Decimal("-500.00")
    assert longa.contratos[1].liberacao_individual == Decimal("409.09")
    assert explicita.liberacao == curta.liberacao - Decimal("2500.00")


def test_sem_liberacao_e_parcela_disponivel_insuficiente():
    assert simular_refinanciamento([], None, 120).situacao == "sem_contratos"
    resultado = simular_refinanciamento([contrato(180, 10000)], 0, 120)
    assert resultado.situacao == "sem_liberacao"
    assert resultado.liberacao == Decimal("0.00")
    assert resultado.cliente is None
    resultado = simular_refinanciamento([contrato(180, 1000)], -200, 120)
    assert resultado.situacao == "parcela_insuficiente"
    assert resultado.liberacao == Decimal("-2111.11")
    assert resultado.comissao is None


@pytest.mark.parametrize("liberacao,regra,cliente,empresa,comissao", [
    ("7999.99", "38", "4959.99", "3040.00", "456.00"),
    ("8000.00", "50", "4000.00", "4000.00", "1480.00"),
    ("8000.01", "50", "4000.01", "4000.00", "1480.00"),
])
def test_limite_divisao_e_comissao(liberacao, regra, cliente, empresa, comissao):
    saldo = Decimal("10000") - Decimal(liberacao)
    s = simular_refinanciamento([contrato("180,00", saldo)], 0, 120)
    assert s.liberacao == Decimal(liberacao)
    assert (s.regra, s.cliente, s.empresa, s.comissao) == (regra, *map(Decimal, (cliente, empresa, comissao)))
    assert s.cliente + s.empresa == s.liberacao
    assert s.cliente + s.empresa_liquida + s.comissao == s.liberacao


def test_arredondamento_financeiro_so_na_saida():
    contratos = [contrato(Decimal("0.005"), 0), contrato(Decimal("0.005"), 0)]
    s = simular_refinanciamento(contratos, 0, 120)
    assert s.liberacao == Decimal("0.56")
    assert s.soma_parcelas == Decimal("0.01")
    assert s.cliente + s.empresa_liquida + s.comissao == s.liberacao


@pytest.mark.parametrize("prazo", [84, 119, 121, 145, "120", 120.0, True, None])
def test_prazos_invalidos(prazo):
    with pytest.raises(ValueError, match="Prazo não suportado"):
        simular_refinanciamento(CONTRATOS, 0, prazo)
    with pytest.raises(ValueError, match="Prazo não suportado"):
        comparar_refinanciamento(CONTRATOS, 0, prazos_elegiveis=[prazo])


@pytest.mark.parametrize("incompleto", [None, {}, contrato("", 0), contrato(100, None), contrato(100, "NaN"), contrato(-1, 0)])
def test_dados_incompletos_nao_geram_oportunidade(incompleto):
    comparacao = comparar_refinanciamento([CONTRATOS[0], incompleto], 0, prazos_elegiveis=(120,))
    assert comparacao["simulacoes"]["120"]["situacao"] == "dados_incompletos"
    assert comparacao["simulacoes"]["120"]["liberacao"] is None
    assert status_oportunidade(comparacao) == "Pendente"


@pytest.mark.parametrize("nula", [None, "", "-", float("nan"), "R$ inválido"])
def test_margem_nao_lida_nao_vira_zero(nula):
    assert simular_refinanciamento(CONTRATOS, nula, 120).situacao == "dados_incompletos"


@pytest.mark.parametrize("texto,valor", [("- R$\u00a01.234,56", "-1234.56"), ("R$ -80,27", "-80.27"),
                                         ("R$ 3.411", "3411"), ("1234.56", "1234.56"), (0, "0")])
def test_moeda_brasileira_e_numerica(texto, valor):
    assert ler_moeda(texto) == Decimal(valor)


def test_elegibilidade_bancaria_por_prazo_e_contrato():
    desconhecido = comparar_refinanciamento(CONTRATOS, 0)
    assert desconhecido["prazo_principal"] is None
    assert desconhecido["simulacoes"]["144"]["elegibilidade"] == "pendente"
    assert status_oportunidade(desconhecido) == "Pendente"

    restrito = comparar_refinanciamento(CONTRATOS, 0, prazos_elegiveis=(144,))
    assert restrito["prazo_principal"] == 144
    assert restrito["simulacoes"]["120"]["liberacao"] is None
    assert restrito["simulacoes"]["120"]["elegibilidade"] == "indisponivel"
    assert restrito["diferenca"] is None

    contraste = contrato(180, 0, "Somente 120", prazos_elegiveis=(120,))
    resultado = comparar_refinanciamento([contraste], 0)
    assert resultado["prazo_principal"] == 120
    assert resultado["simulacoes"]["144"]["contratos"][0]["motivo"] == "prazo_indisponivel"


def test_simulacoes_simultaneas_isolam_contexto():
    def executar(i):
        with localcontext() as contexto:
            contexto.prec = 4
            return simular_refinanciamento(CONTRATOS, -i, (120, 144)[i % 2]).liberacao

    com_margens = list(map(executar, range(120)))
    with ThreadPoolExecutor(max_workers=12) as pool:
        assert list(pool.map(executar, range(120))) == com_margens


def test_lote_exporta_e_preserva_historico(tmp_path, monkeypatch):
    for variavel in ("PROGRESSO_XLSX", "RESULTADO_XLSX", "COM_REFIN_XLSX", "RESULTADO_CSV", "COM_REFIN_CSV"):
        monkeypatch.setattr(bot, variavel, str(tmp_path / getattr(bot, variavel)))
    monkeypatch.setattr(bot, "ESTADO_EXECUCAO_JSON", str(tmp_path / "_estado_execucao.json"))

    confirmada = comparar_refinanciamento(CONTRATOS, "-80,27", prazos_elegiveis=(120, 144))
    pendente = comparar_refinanciamento(CONTRATOS, "-80,27")
    chamadas = iter([(confirmada, CONTRATOS), (pendente, CONTRATOS)])

    def consultar(page):
        comparacao, contratos = next(chamadas)
        return "Sim", comparacao, contratos, "-80,27"

    from types import SimpleNamespace

    for nome in ("_keepalive", "_fechar_abas_extras", "voltar_ao_formulario", "clicar_simular_consignado", "fechar_modais"):
        monkeypatch.setattr(bot, nome, lambda *args: None)
    monkeypatch.setattr(bot, "sessao_expirada", lambda page: False)
    monkeypatch.setattr(bot, "preencher_formulario", lambda *args: ("62990000001", True))
    monkeypatch.setattr(bot, "verificar_refinanciamento", consultar)
    monkeypatch.setattr(bot.time, "sleep", lambda *args: None)

    entrada = pd.DataFrame([{"CPF": "52998224725", "Tem_Emprestimo": "Sim", "Reducao_Total": "500.00"},
                            {"CPF": "11144477735"}, {"CPF": "12345678909"}])
    resultado = bot.processar_clientes(SimpleNamespace(context=None), entrada)
    assert list(resultado["Tem_Emprestimo"]) == ["Sim", "Sim", "Pendente"]
    assert list(resultado["Reducao_Total"]) == ["500.00", "18938.07", ""]
    xlsx = pd.read_excel(bot.RESULTADO_XLSX, dtype=str).fillna("")
    csv = pd.read_csv(bot.RESULTADO_CSV, sep=";", dtype=str).fillna("")
    pd.testing.assert_frame_equal(xlsx, csv)
    assert list(xlsx["Comissao_120x"]) == ["", "3503.54", "3503.54"]
    assert list(xlsx["Elegibilidade_144x"]) == ["", "confirmada", "pendente"]
    assert list(bot.carregar_dados()["Tem_Emprestimo"]) == ["Sim", "Sim", "Pendente"]
    assert list(pd.read_csv(bot.COM_REFIN_CSV, sep=";", dtype=str)["Reducao_Total"]) == ["18938.07"]

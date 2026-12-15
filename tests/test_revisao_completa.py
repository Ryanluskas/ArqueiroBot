"""Suíte obrigatória de revisão completa do ArqueiroBot."""

from __future__ import annotations

import json
import queue
import sys
import tkinter as tk
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from playwright.sync_api import Error as PlaywrightError

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import analise  # noqa: E402
import bot  # noqa: E402
from gui import BotGUI, filtrar_e_ordenar_analises  # noqa: E402
from refinanciamento import (  # noqa: E402
    COEFICIENTES,
    LIMITE_MARGEM_NEGATIVA,
    VERSAO_CALCULO,
    comparar_refinanciamento,
    margem_excede_limite,
    simular_refinanciamento,
)


def _patch_arquivos_bot(monkeypatch, tmp_path: Path):
    for var in (
        "ARQUIVO_ENTRADA",
        "PROGRESSO_XLSX",
        "RESULTADO_XLSX",
        "COM_REFIN_XLSX",
        "RESULTADO_CSV",
        "COM_REFIN_CSV",
        "ESTADO_EXECUCAO_JSON",
    ):
        nome = Path(getattr(bot, var)).name
        monkeypatch.setattr(bot, var, str(tmp_path / nome))
    bot.python_stop_event.clear()
    bot._pause_event.clear()
    while not bot._status_queue.empty():
        try:
            bot._status_queue.get_nowait()
        except queue.Empty:
            break


def _mock_fluxo_portal(monkeypatch, consulta_fn):
    for nome in (
        "_keepalive",
        "_fechar_abas_extras",
        "voltar_ao_formulario",
        "clicar_simular_consignado",
        "fechar_modais",
    ):
        monkeypatch.setattr(bot, nome, lambda *args, **kwargs: None)
    monkeypatch.setattr(bot, "sessao_expirada", lambda _page: False)
    monkeypatch.setattr(bot, "preencher_formulario", lambda *args: ("18999990001", True))
    monkeypatch.setattr(bot, "verificar_refinanciamento", consulta_fn)
    monkeypatch.setattr(bot.time, "sleep", lambda _s: None)


def _contrato(parcela, saldo, *, nome="7******01", parcelas="144", pagas="10", taxa="1,80% a.m"):
    return {
        "contrato": nome,
        "valor_parcela": parcela,
        "saldo_devedor": saldo,
        "parcelas": parcelas,
        "parcelas_pagas": pagas,
        "taxa": taxa,
    }


# ---------------------------------------------------------------------------
# 1. Lista nova
# ---------------------------------------------------------------------------
def test_1_lista_nova_metricas_coerentes(monkeypatch, tmp_path):
    _patch_arquivos_bot(monkeypatch, tmp_path)
    csv_in = Path(bot.ARQUIVO_ENTRADA)
    csv_in.write_text(
        "NOME,CPF/CNPJ,DDD,FONE,Tem_Emprestimo\n"
        "ANA SILVA,52998224725,18,999990001,Sim\n"
        "BRUNO LIMA,11144477735,18,999990002,Sim\n",
        encoding="utf-8-sig",
    )

    df, metricas = bot.carregar_e_reconstruir_dados(salvar=False)
    assert len(df) == 2
    assert metricas["total"] == 2
    assert metricas["processados"] == 0
    assert metricas["aguardando"] == 2
    assert metricas["com_oportunidade"] == 0
    assert metricas["taxa_sucesso_tecnico"] is None
    assert metricas["taxa_aproveitamento"] is None
    assert list(df["Status_Operacional"]) == ["Aguardando", "Aguardando"]


# ---------------------------------------------------------------------------
# 2. Lista parcialmente processada (sem dupla contagem e taxas diferenciadas)
# ---------------------------------------------------------------------------
def test_2_lista_parcialmente_processada_sem_dupla_contagem():
    c_bom = _contrato("R$ 1.268,49", "R$ 51.231,79", parcelas="144", pagas="10", taxa="1,95% a.m")
    comp_ambos = comparar_refinanciamento([c_bom], "R$ 100,00")
    comp_so_144 = comparar_refinanciamento(
        [_contrato("R$ 650,00", "R$ 37.260,00", parcelas="144", pagas="10", taxa="1,85% a.m")],
        "R$ 50,00",
    )
    comp_sem_opp = comparar_refinanciamento(
        [_contrato("R$ 200,00", "R$ 20.000,00", parcelas="144", pagas="10", taxa="1,40% a.m")],
        "R$ 0,00",
    )
    comp_sem_ct = comparar_refinanciamento([], "R$ 300,00")

    linhas = [
        # 1) Oportunidade nos DOIS prazos (120x e 144x) — deve contar 1 cliente único
        {
            "Nome": "CLI AMBOS", "CPF": "11111111111", "Margem_Livre": "R$ 100,00",
            "Tem_Emprestimo": "Pendente", "Status_Resultado": "Pendente",
            "Contrato_1": "1***1", "Valor_Parcela_1": "R$ 1.268,49", "Saldo_Devedor_1": "R$ 51.231,79",
            "Parcelas_1": "144", "Parcelas_Pagas_1": "10", "Taxa_1": "1,95% a.m",
            **bot._colunas_simulacao(comp_ambos),
        },
        # 2) Oportunidade somente em 144x
        {
            "Nome": "CLI SO 144", "CPF": "22222222222", "Margem_Livre": "R$ 50,00",
            "Tem_Emprestimo": "Pendente", "Status_Resultado": "Pendente",
            "Contrato_1": "2***2", "Valor_Parcela_1": "R$ 650,00", "Saldo_Devedor_1": "R$ 37.260,00",
            "Parcelas_1": "144", "Parcelas_Pagas_1": "10", "Taxa_1": "1,85% a.m",
            **bot._colunas_simulacao(comp_so_144),
        },
        # 3) Sem oportunidade
        {
            "Nome": "CLI SEM OPP", "CPF": "33333333333", "Margem_Livre": "R$ 0,00",
            "Tem_Emprestimo": "Não", "Status_Resultado": "Não",
            "Contrato_1": "3***3", "Valor_Parcela_1": "R$ 200,00", "Saldo_Devedor_1": "R$ 20.000,00",
            "Parcelas_1": "144", "Parcelas_Pagas_1": "10", "Taxa_1": "1,40% a.m",
            **bot._colunas_simulacao(comp_sem_opp),
        },
        # 4) Sem contratos
        {
            "Nome": "CLI SEM CT", "CPF": "44444444444", "Margem_Livre": "R$ 300,00",
            "Tem_Emprestimo": "Não", "Status_Resultado": "Não",
            **bot._colunas_simulacao(comp_sem_ct),
        },
        # 5) Erro técnico
        {
            "Nome": "CLI ERRO", "CPF": "55555555555",
            "Tem_Emprestimo": "Erro", "Status_Resultado": "Erro",
        },
        # 6) Aguardando
        {
            "Nome": "CLI AGUARDANDO", "CPF": "66666666666",
        },
    ]

    df, m = analise.reconstruir_dataframe(pd.DataFrame(linhas).fillna(""))
    assert m["total"] == 6
    assert m["processados"] == 5
    assert m["aguardando"] == 1
    assert m["com_oportunidade"] == 2
    assert m["oportunidade_120x"] == 1
    assert m["oportunidade_144x"] == 2
    assert m["sem_oportunidade"] == 1
    assert m["sem_contratos"] == 1
    assert m["erros"] == 1
    assert m["validos"] == 4
    # Sucesso técnico = 4 / 5 = 80.0% | Aproveitamento comercial = 2 / 4 = 50.0%
    assert m["taxa_sucesso_tecnico"] == 80.0
    assert m["taxa_aproveitamento"] == 50.0


# ---------------------------------------------------------------------------
# 3. Cliente sem contratos
# ---------------------------------------------------------------------------
def test_3_cliente_sem_contratos(monkeypatch, tmp_path):
    _patch_arquivos_bot(monkeypatch, tmp_path)
    _mock_fluxo_portal(
        monkeypatch,
        lambda _p: ("Não", comparar_refinanciamento([], "R$ 497,73"), [], "R$ 497,73"),
    )
    entrada = pd.DataFrame([{"Nome": "SEM CONTRATO", "CPF": "52998224725"}])
    res = bot.processar_clientes(SimpleNamespace(context=None), entrada)
    a = analise.analisar_cliente(res.iloc[0].to_dict())
    assert a["status_operacional"] == analise.STATUS_OP_SEM_CONTRATOS
    assert a["classificacao"] == "—"
    assert a["qtd_contratos"] == 0


# ---------------------------------------------------------------------------
# 4. Cliente com múltiplos contratos
# ---------------------------------------------------------------------------
def test_4_cliente_multiplos_contratos():
    c1 = _contrato("R$ 798,61", "R$ 40.620,00", nome="7******82", parcelas="109", pagas="13", taxa="1,52% a.m")
    c2 = _contrato("R$ 365,00", "R$ 21.165,02", nome="8******85", parcelas="144", pagas="1", taxa="1,85% a.m")
    comp = comparar_refinanciamento([c1, c2], "R$ 1,48")
    row = {
        "Nome": "MULTIPLOS", "CPF": "01555756867", "Margem_Livre": "R$ 1,48",
        "Tem_Emprestimo": "Pendente", "Status_Resultado": "Pendente",
        "Contrato_1": c1["contrato"], "Valor_Parcela_1": c1["valor_parcela"],
        "Saldo_Devedor_1": c1["saldo_devedor"], "Parcelas_1": c1["parcelas"],
        "Parcelas_Pagas_1": c1["parcelas_pagas"], "Taxa_1": c1["taxa"],
        "Contrato_2": c2["contrato"], "Valor_Parcela_2": c2["valor_parcela"],
        "Saldo_Devedor_2": c2["saldo_devedor"], "Parcelas_2": c2["parcelas"],
        "Parcelas_Pagas_2": c2["parcelas_pagas"], "Taxa_2": c2["taxa"],
        **bot._colunas_simulacao(comp),
    }
    a = analise.analisar_cliente(row)
    assert a["qtd_contratos"] == 2
    assert a["soma_parcelas_total"] == Decimal("1163.61")
    assert a["saldo_devedor_total"] == Decimal("61785.02")
    assert a["oportunidade_120x"] is True
    assert a["oportunidade_144x"] is True
    # Em 120x o contrato 2 é negativo e excluído automaticamente; em 144x ambos entram
    assert a["contratos"][1]["incluido_120x"] is False
    assert a["contratos"][1]["incluido_144x"] is True


# ---------------------------------------------------------------------------
# 5. Cliente com margem negativa (tolerância R$ 50 vs insuficiente)
# ---------------------------------------------------------------------------
def test_5_margem_negativa_e_limite_operacional():
    c = _contrato("R$ 705,11", "R$ 32.000,00", parcelas="144", pagas="9", taxa="1,96% a.m")

    # Dentro do limite (-R$ 38,94 >= -R$ 50,00)
    assert margem_excede_limite("-R$ 38,94") is False
    comp_ok = comparar_refinanciamento([c], "-R$ 38,94")
    row_ok = {
        "Nome": "MARGEM TOLERAVEL", "CPF": "111", "Margem_Livre": "-R$ 38,94",
        "Contrato_1": c["contrato"], "Valor_Parcela_1": c["valor_parcela"],
        "Saldo_Devedor_1": c["saldo_devedor"], "Parcelas_1": c["parcelas"],
        "Parcelas_Pagas_1": c["parcelas_pagas"], "Taxa_1": c["taxa"],
        **bot._colunas_simulacao(comp_ok),
    }
    a_ok = analise.analisar_cliente(row_ok)
    assert a_ok["status_operacional"] == analise.STATUS_OP_COM_OPORTUNIDADE
    assert "margem_negativa_tolerancia" in a_ok["alertas"]

    # Acima do limite (-R$ 56,71 < -R$ 50,00) -> bloqueado operacionalmente
    assert margem_excede_limite("-R$ 56,71") is True
    comp_exc = comparar_refinanciamento([c], "-R$ 56,71")
    row_exc = dict(row_ok, Nome="MARGEM EXCEDIDA", Margem_Livre="-R$ 56,71", **bot._colunas_simulacao(comp_exc))
    a_exc = analise.analisar_cliente(row_exc)
    assert a_exc["status_operacional"] == analise.STATUS_OP_MARGEM_INSUFICIENTE
    assert "margem_negativa_excedida" in a_exc["alertas"]
    assert a_exc["oportunidade_120x"] is False
    assert a_exc["oportunidade_144x"] is False

    # Também valida parâmetro opcional direto no motor financeiro
    sim_lim = simular_refinanciamento(
        [c], "-R$ 56,71", 120, limite_margem_negativa=LIMITE_MARGEM_NEGATIVA
    )
    assert sim_lim.situacao == "margem_insuficiente"


# ---------------------------------------------------------------------------
# 6. Saldo devedor ausente (nunca vira zero)
# ---------------------------------------------------------------------------
def test_6_saldo_devedor_ausente_nunca_vira_zero(monkeypatch, tmp_path):
    _patch_arquivos_bot(monkeypatch, tmp_path)
    contratos_sem_saldo = [
        {"contrato": "7******99", "parcelas": "120", "valor_parcela": "R$ 500,00",
         "taxa": "1,80% a.m", "parcelas_pagas": "10", "saldo_devedor": ""}
    ]
    comp = comparar_refinanciamento(contratos_sem_saldo, "R$ 100,00")
    assert comp["simulacoes"]["120"]["situacao"] == "dados_incompletos"
    assert comp["simulacoes"]["120"]["liberacao"] is None

    _mock_fluxo_portal(
        monkeypatch,
        lambda _p: ("Sim", comp, contratos_sem_saldo, "R$ 100,00"),
    )
    entrada = pd.DataFrame([{"Nome": "SEM SALDO", "CPF": "52998224725"}])
    res = bot.processar_clientes(SimpleNamespace(context=None), entrada)
    row = res.iloc[0].to_dict()
    assert row["Saldo_Devedor_Total"] == ""
    assert row["Liberacao_120x"] == ""
    assert row["Status_Operacional"] == analise.STATUS_OP_PENDENTE
    assert row["Classificacao"] == "Pendente"
    a = analise.analisar_cliente(row)
    assert "saldo_ausente" in a["alertas"]


# ---------------------------------------------------------------------------
# 7. Contratos próximos de terminar, taxas competitivas e classes S/A/B/C
# ---------------------------------------------------------------------------
def test_7_classificacoes_qualidade_e_ordenacao_por_vantagem():
    def _mk(nome, taxa, pagas, orig, parcela, saldo, margem="R$ 200,00"):
        c = _contrato(parcela, saldo, nome=nome, parcelas=str(orig), pagas=str(pagas), taxa=taxa)
        comp = comparar_refinanciamento([c], margem)
        row = {
            "Nome": nome, "CPF": nome, "Margem_Livre": margem,
            "Contrato_1": nome, "Valor_Parcela_1": parcela, "Saldo_Devedor_1": saldo,
            "Parcelas_1": str(orig), "Parcelas_Pagas_1": str(pagas), "Taxa_1": taxa,
            **bot._colunas_simulacao(comp),
        }
        return analise.analisar_cliente(row)

    # S: taxa 2,20%, 144 originais, 4 pagas (140 restantes >= 120) -> reduz juros e prazo
    s_item = _mk("CLIENTE_S", "2,20% a.m", 4, 144, "R$ 700,00", "R$ 30.000,00")
    # A: taxa 1,95%, 96 originais, 0 pagas (96 restantes >= 48)
    a_item = _mk("CLIENTE_A", "1,95% a.m", 0, 96, "R$ 700,00", "R$ 30.000,00")
    # B: taxa 1,62%, 72 originais, 12 pagas (60 restantes) -> moderada
    b_item = _mk("CLIENTE_B", "1,62% a.m", 12, 72, "R$ 700,00", "R$ 30.000,00")
    # C: próximo de terminar (69/71 pagas, 2 restantes) mesmo liberando valor alto!
    c_prox = _mk("CLIENTE_C_PROX", "1,85% a.m", 69, 71, "R$ 1.200,00", "R$ 2.300,00")
    # C: taxa competitiva (1,19% a.m <= 1,50%)
    c_taxa = _mk("CLIENTE_C_TAXA", "1,19% a.m", 10, 144, "R$ 900,00", "R$ 35.000,00")

    assert s_item["classificacao"] == "S"
    assert a_item["classificacao"] == "A"
    assert b_item["classificacao"] == "B"
    assert c_prox["classificacao"] == "C"
    assert "proximo_termino" in c_prox["alertas"]
    assert c_taxa["classificacao"] == "C"
    assert "taxa_competitiva" in c_taxa["alertas"]

    # Ordenação por vantagem coloca S > A > B > C, mesmo com C_PROX liberando mais dinheiro
    ordenados = filtrar_e_ordenar_analises(
        [c_prox, b_item, c_taxa, a_item, s_item],
        ordenar_por="Mais vantajosos (S→C)",
    )
    assert [x["nome"] for x in ordenados[:3]] == ["CLIENTE_S", "CLIENTE_A", "CLIENTE_B"]
    assert all(x["classificacao"] == "C" for x in ordenados[3:])


# ---------------------------------------------------------------------------
# 8. Fechamento inesperado do navegador (TargetClosedError / Context fechado)
# ---------------------------------------------------------------------------
def test_8_fechamento_inesperado_navegador_nao_corrompe_nem_marca_erro(monkeypatch, tmp_path):
    _patch_arquivos_bot(monkeypatch, tmp_path)

    class _CtxMorto:
        @property
        def pages(self):
            raise PlaywrightError("Target page, context or browser has been closed")

    def _consulta_que_fecha_brave(_page):
        raise PlaywrightError("Target page, context or browser has been closed")

    _mock_fluxo_portal(monkeypatch, _consulta_que_fecha_brave)
    entrada = pd.DataFrame([
        {"Nome": "CLIENTE EM CURSO", "CPF": "52998224725"},
        {"Nome": "PROXIMO CLIENTE", "CPF": "11144477735"},
    ])

    with pytest.raises(bot.NavegadorFechadoError):
        bot.processar_clientes(SimpleNamespace(context=_CtxMorto()), entrada)

    # Cliente interrompido não foi gravado como Erro/Não; continua elegível para retomada
    assert entrada.iloc[0]["Tem_Emprestimo"] == ""
    assert entrada.iloc[0]["Status_Resultado"] == ""


def test_8b_main_gui_recupera_apos_queda_de_navegador(monkeypatch, tmp_path):
    _patch_arquivos_bot(monkeypatch, tmp_path)
    pd.DataFrame([
        {"Nome": "CLI 1", "CPF": "52998224725"},
        {"Nome": "CLI 2", "CPF": "11144477735"},
    ]).to_excel(bot.PROGRESSO_XLSX, index=False)

    monkeypatch.setattr(bot.time, "sleep", lambda _s: None)
    monkeypatch.setattr(bot, "_aplicar_stealth", lambda _p: None)
    monkeypatch.setattr(bot, "tentar_login_automatico", lambda _p: True)

    class _PageFalsa:
        def is_closed(self):
            return False

        @property
        def url(self):
            return "https://www.parceirosantander.com.br/spa-base/logged-area/recommendation/"

        def evaluate(self, _js):
            return self.url

        def goto(self, *_a, **_kw):
            pass

    class _CtxFalso:
        def __init__(self):
            self.pages = [_PageFalsa()]

        def on(self, *_a, **_kw):
            pass

        def remove_listener(self, *_a, **_kw):
            pass

        def grant_permissions(self, *_a, **_kw):
            pass

        def add_init_script(self, *_a, **_kw):
            pass

        def close(self):
            pass

    class _PwFalso:
        def __init__(self):
            self.chromium = self

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def launch_persistent_context(self, **_kw):
            return _CtxFalso()

    monkeypatch.setattr(bot, "sync_playwright", lambda: _PwFalso())

    chamadas = {"n": 0}
    c_bom = _contrato("R$ 1.268,49", "R$ 51.231,79", parcelas="144", pagas="10", taxa="1,95% a.m")

    def _proc_falso(_page, df, *, modo="continuar"):
        chamadas["n"] += 1
        if chamadas["n"] == 1:
            # Simula salvar cliente 1 e cair antes do cliente 2
            comp = comparar_refinanciamento([c_bom], "R$ 100,00")
            for k, v in bot._colunas_simulacao(comp).items():
                df[k] = ""
                df.at[0, k] = v
            df.at[0, "Tem_Emprestimo"] = "Pendente"
            df.at[0, "Status_Resultado"] = "Pendente"
            df.at[0, "Margem_Livre"] = "R$ 100,00"
            df.at[0, "Contrato_1"] = c_bom["contrato"]
            df.at[0, "Valor_Parcela_1"] = c_bom["valor_parcela"]
            df.at[0, "Saldo_Devedor_1"] = c_bom["saldo_devedor"]
            df.at[0, "Parcelas_1"] = c_bom["parcelas"]
            df.at[0, "Parcelas_Pagas_1"] = c_bom["parcelas_pagas"]
            df.at[0, "Taxa_1"] = c_bom["taxa"]
            analise.enriquecer_linha_df(df, 0, recalcular_simulacao=False)
            bot._salvar_excel(df)
            raise bot.NavegadorFechadoError("Brave fechou")
        # Na 2ª sessão, conclui cliente 2 sem reprocessar o 1
        comp = comparar_refinanciamento([], "R$ 200,00")
        for k, v in bot._colunas_simulacao(comp).items():
            df.at[1, k] = v
        df.at[1, "Tem_Emprestimo"] = "Não"
        df.at[1, "Status_Resultado"] = "Não"
        df.at[1, "Margem_Livre"] = "R$ 200,00"
        analise.enriquecer_linha_df(df, 1, recalcular_simulacao=False)
        bot._salvar_excel(df)
        return df

    monkeypatch.setattr(bot, "processar_clientes", _proc_falso)
    bot.main_gui()

    assert chamadas["n"] == 2
    df_final, m = bot.carregar_e_reconstruir_dados(salvar=False)
    assert m["processados"] == 2
    assert list(df_final["Status_Operacional"]) == ["Com oportunidade", "Sem contratos"]


# ---------------------------------------------------------------------------
# 9. Pausar, retomar e reprocessamento seletivo de erros/pendentes
# ---------------------------------------------------------------------------
def test_9_pausar_retomar_e_reprocessar_falhas(monkeypatch, tmp_path):
    _patch_arquivos_bot(monkeypatch, tmp_path)
    c_bom = _contrato("R$ 1.268,49", "R$ 51.231,79", parcelas="144", pagas="10", taxa="1,95% a.m")

    consultados: list[str] = []
    pausa_observada = {"passou_pela_pausa": False}

    def _sleep_com_pausa(seg):
        if bot._pause_event.is_set():
            pausa_observada["passou_pela_pausa"] = True
            bot._pause_event.clear()

    def _consulta_com_pausa(page):
        idx_call = len(consultados)
        consultados.append(f"call_{idx_call}")
        if idx_call == 0:
            # Pausa ao concluir o 1º cliente; o loop deve entrar na espera e só retomar ao limpar
            bot._pause_event.set()
            return "Sim", comparar_refinanciamento([c_bom], "R$ 100,00"), [c_bom], "R$ 100,00"
        if idx_call in (1, 2):
            # Falha nas 2 tentativas do 2º cliente -> status Erro
            raise RuntimeError("falha temporaria do portal")
        return "Não", comparar_refinanciamento([], "R$ 300,00"), [], "R$ 300,00"

    _mock_fluxo_portal(monkeypatch, _consulta_com_pausa)
    monkeypatch.setattr(bot.time, "sleep", _sleep_com_pausa)

    entrada = pd.DataFrame([
        {"Nome": "CLI OK", "CPF": "52998224725"},
        {"Nome": "CLI ERRO", "CPF": "11144477735"},
        {"Nome": "CLI AGUARDANDO", "CPF": "12345678909", "Tem_Emprestimo": ""},
    ])
    res = bot.processar_clientes(SimpleNamespace(context=None), entrada)
    assert pausa_observada["passou_pela_pausa"] is True
    assert res.iloc[0]["Status_Operacional"] == "Com oportunidade"
    assert res.iloc[1]["Status_Operacional"] == "Erro"
    assert res.iloc[2]["Status_Operacional"] == "Sem contratos"

    # Reprocessa exclusivamente erros/pendentes — NÃO toca CLI OK nem CLI AGUARDANDO
    res.at[2, "Tem_Emprestimo"] = ""
    res.at[2, "Status_Resultado"] = ""
    res.at[2, "Status_Operacional"] = ""
    res.at[2, "Versao_Calculo"] = ""
    res.at[2, "Margem_Livre"] = ""
    consultados.clear()

    def _consulta_reproc(_page):
        consultados.append("reproc")
        return "Não", comparar_refinanciamento([], "R$ 250,00"), [], "R$ 250,00"

    monkeypatch.setattr(bot, "verificar_refinanciamento", _consulta_reproc)
    res2 = bot.processar_clientes(SimpleNamespace(context=None), res, modo="reprocessar_falhas")
    assert len(consultados) == 1
    assert res2.iloc[0]["Status_Operacional"] == "Com oportunidade"
    assert res2.iloc[1]["Status_Operacional"] == "Sem contratos"
    assert res2.iloc[2]["Status_Operacional"] == ""


# ---------------------------------------------------------------------------
# 10. Reiniciar o programa (persistência de progresso e estado de execução)
# ---------------------------------------------------------------------------
def test_10_reiniciar_programa_recupera_estado_e_retoma(monkeypatch, tmp_path):
    _patch_arquivos_bot(monkeypatch, tmp_path)
    c_bom = _contrato("R$ 1.268,49", "R$ 51.231,79", parcelas="144", pagas="10", taxa="1,95% a.m")

    _mock_fluxo_portal(
        monkeypatch,
        lambda _p: ("Sim", comparar_refinanciamento([c_bom], "R$ 100,00"), [c_bom], "R$ 100,00"),
    )

    entrada = pd.DataFrame([
        {"Nome": "PRIMEIRO", "CPF": "52998224725"},
        {"Nome": "SEGUNDO", "CPF": "11144477735"},
    ])
    # Simula parar após o 1º cliente
    orig_salvar = bot._salvar_excel

    def _parar_no_primeiro(df):
        orig_salvar(df)
        bot.python_stop_event.set()

    monkeypatch.setattr(bot, "_salvar_excel", _parar_no_primeiro)
    bot.processar_clientes(SimpleNamespace(context=None), entrada)

    # Simula reinício do programa: limpa eventos e recarrega do disco
    bot.python_stop_event.clear()
    monkeypatch.setattr(bot, "_salvar_excel", orig_salvar)

    df_reloaded, m1 = bot.carregar_e_reconstruir_dados(salvar=False)
    estado_reloaded = bot.carregar_estado_execucao()
    assert m1["processados"] == 1
    assert m1["aguardando"] == 1
    assert estado_reloaded["clientes_cronometrados"] == 1
    assert estado_reloaded["ultimo_cliente"]["nome"] == "PRIMEIRO"

    chamadas = []

    def _segunda_rodada(_p):
        chamadas.append("segundo")
        return "Não", comparar_refinanciamento([], "R$ 50,00"), [], "R$ 50,00"

    monkeypatch.setattr(bot, "verificar_refinanciamento", _segunda_rodada)
    bot.processar_clientes(SimpleNamespace(context=None), df_reloaded)
    assert chamadas == ["segundo"]
    _, m2 = bot.carregar_e_reconstruir_dados(salvar=False)
    assert m2["processados"] == 2
    assert m2["aguardando"] == 0


# ---------------------------------------------------------------------------
# 11. Exportação CSV e XLSX (consistência e presença de saldos devedores)
# ---------------------------------------------------------------------------
def test_11_exportacao_csv_e_xlsx_com_saldos(monkeypatch, tmp_path):
    _patch_arquivos_bot(monkeypatch, tmp_path)
    c_bom = _contrato("R$ 1.268,49", "R$ 51.231,79", parcelas="144", pagas="10", taxa="1,95% a.m")
    _mock_fluxo_portal(
        monkeypatch,
        lambda _p: ("Sim", comparar_refinanciamento([c_bom], "R$ 100,00", prazos_elegiveis=(120, 144)), [c_bom], "R$ 100,00"),
    )
    entrada = pd.DataFrame([{"Nome": "EXPORT TEST", "CPF": "52998224725"}])
    bot.processar_clientes(SimpleNamespace(context=None), entrada)

    xlsx = pd.read_excel(bot.RESULTADO_XLSX, dtype=str).fillna("")
    csv = pd.read_csv(bot.RESULTADO_CSV, sep=";", dtype=str, encoding="utf-8-sig").fillna("")
    pd.testing.assert_frame_equal(xlsx, csv)
    assert xlsx.loc[0, "Saldo_Devedor_Total"] == "51231.79"
    assert xlsx.loc[0, "Saldo_Devedor_1"] == "R$ 51.231,79"
    assert xlsx.loc[0, "Classificacao"] == "S"
    assert xlsx.loc[0, "Status_Operacional"] == "Com oportunidade"


# ---------------------------------------------------------------------------
# 12. Consistência entre painel (BotGUI), aba Resultados e arquivos exportados
# ---------------------------------------------------------------------------
def test_12_consistencia_painel_resultados_e_exportacao(monkeypatch, tmp_path):
    _patch_arquivos_bot(monkeypatch, tmp_path)
    c_s = _contrato("R$ 1.268,49", "R$ 51.231,79", nome="1***1", parcelas="144", pagas="10", taxa="2,10% a.m")
    c_c = _contrato("R$ 800,00", "R$ 1.500,00", nome="2***2", parcelas="72", pagas="70", taxa="1,80% a.m")

    chamadas = iter([
        ("Sim", comparar_refinanciamento([c_s], "R$ 100,00"), [c_s], "R$ 100,00"),
        ("Sim", comparar_refinanciamento([c_c], "R$ 100,00"), [c_c], "R$ 100,00"),
        ("Não", comparar_refinanciamento([], "R$ 250,00"), [], "R$ 250,00"),
    ])
    _mock_fluxo_portal(monkeypatch, lambda _p: next(chamadas))
    entrada = pd.DataFrame([
        {"Nome": "CLIENTE S", "CPF": "52998224725"},
        {"Nome": "CLIENTE C", "CPF": "11144477735"},
        {"Nome": "CLIENTE SEM CT", "CPF": "12345678909"},
    ])
    bot.processar_clientes(SimpleNamespace(context=None), entrada)

    root = tk.Tk()
    root.withdraw()
    try:
        app = BotGUI(root)
        app.root.update_idletasks()

        xlsx = pd.read_excel(bot.RESULTADO_XLSX, dtype=str).fillna("")
        csv = pd.read_csv(bot.RESULTADO_CSV, sep=";", dtype=str, encoding="utf-8-sig").fillna("")
        m_xlsx = analise.calcular_metricas_lote(xlsx)
        m_csv = analise.calcular_metricas_lote(csv)

        assert app._metricas == m_xlsx == m_csv
        assert app._cards["total"][0].cget("text") == "3"
        assert app._cards["processados"][0].cget("text") == "3"
        assert app._cards["opp_120x"][0].cget("text") == "2"
        assert app._cards["opp_144x"][0].cget("text") == "2"
        assert app._cards["sem_contratos"][0].cget("text") == "1"
        assert app._cards["sucesso_tecnico"][0].cget("text") == "100%"
        assert app._cards["aproveitamento"][0].cget("text") == "66,7%"

        # Aba Resultados: 8 colunas iniciais e ordenação padrão coloca S antes de C
        assert len(app._tree["columns"]) == 8
        assert app._analises_visiveis[0]["nome"] == "CLIENTE S"
        assert app._analises_visiveis[1]["nome"] == "CLIENTE C"

        # Filtro por classificação S
        app._flt_classif.set("S")
        app.root.update_idletasks()
        assert [a["nome"] for a in app._analises_visiveis] == ["CLIENTE S"]

        # Modal de detalhes sem erros
        app._mostrar_modal_cliente(app._analises_visiveis[0])
        app.root.update_idletasks()
    finally:
        root.destroy()


def test_12b_filtros_completos_resultados():
    c_s = _contrato("R$ 1.268,49", "R$ 51.231,79", nome="1***1", parcelas="144", pagas="10", taxa="2,10% a.m")
    c_a = _contrato("R$ 700,00", "R$ 30.000,00", nome="2***2", parcelas="96", pagas="0", taxa="1,95% a.m")
    c_c = _contrato("R$ 900,00", "R$ 1.500,00", nome="3***3", parcelas="72", pagas="70", taxa="1,80% a.m")
    c_144 = _contrato("R$ 650,00", "R$ 37.260,00", nome="4***4", parcelas="144", pagas="60", taxa="1,60% a.m")
    c_marg = _contrato("R$ 1.268,49", "R$ 51.231,79", nome="6***6", parcelas="96", pagas="10", taxa="1,85% a.m")
    c_sem_saldo = _contrato("R$ 500,00", "", nome="5***5", parcelas="120", pagas="10", taxa="1,80% a.m")

    def _ana(nome, contratos, margem, erro=False):
        if erro:
            return analise.analisar_cliente({"Nome": nome, "CPF": nome, "Tem_Emprestimo": "Erro", "Status_Resultado": "Erro"})
        comp = comparar_refinanciamento(contratos, margem)
        row = {"Nome": nome, "CPF": nome, "Margem_Livre": margem, **bot._colunas_simulacao(comp)}
        for idx, c in enumerate(contratos, 1):
            row[f"Contrato_{idx}"] = c["contrato"]
            row[f"Valor_Parcela_{idx}"] = c["valor_parcela"]
            row[f"Saldo_Devedor_{idx}"] = c["saldo_devedor"]
            row[f"Parcelas_{idx}"] = c["parcelas"]
            row[f"Parcelas_Pagas_{idx}"] = c["parcelas_pagas"]
            row[f"Taxa_{idx}"] = c["taxa"]
        return analise.analisar_cliente(row)

    itens = [
        _ana("CLI_S", [c_s], "R$ 500,00"),
        _ana("CLI_A", [c_a], "R$ 150,00"),
        _ana("CLI_C_ALTO", [c_c], "R$ 10,00"),
        _ana("CLI_SO_144", [c_144], "R$ 50,00"),
        _ana("CLI_MARGEM", [c_marg], "-R$ 80,00"),
        _ana("CLI_PEND", [c_sem_saldo], "R$ 100,00"),
        _ana("CLI_SEM_CT", [], "R$ 200,00"),
        _ana("CLI_ERRO", [], "", erro=True),
    ]

    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, classificacao="S e A")] == ["CLI_S", "CLI_A"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, classificacao="Pendente")] == ["CLI_PEND"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, status="Oportunidade 120x")] == ["CLI_S", "CLI_A", "CLI_C_ALTO"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, status="Oportunidade 144x")] == ["CLI_S", "CLI_A", "CLI_SO_144", "CLI_C_ALTO"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, status="Margem insuficiente")] == ["CLI_MARGEM"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, status="Sem contratos")] == ["CLI_SEM_CT"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, status="Erro")] == ["CLI_ERRO"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, margem_min="200")] == ["CLI_S", "CLI_SEM_CT"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, taxa_min="2,00")] == ["CLI_S"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, prazo_rest_min="100")] == ["CLI_S", "CLI_PEND"]
    assert [x["nome"] for x in filtrar_e_ordenar_analises(itens, liberacao_min="40000")] == ["CLI_C_ALTO"]

    # Ordenação por vantagem coloca CLI_S/CLI_A/CLI_SO_144 acima de CLI_C_ALTO; por liberação 120x coloca CLI_C_ALTO em 1º
    por_vantagem = filtrar_e_ordenar_analises(itens, status="Com oportunidade", ordenar_por="Mais vantajosos (S→C)")
    por_lib = filtrar_e_ordenar_analises(itens, status="Com oportunidade", ordenar_por="Liberação 120x")
    assert por_vantagem[0]["nome"] == "CLI_S"
    assert por_vantagem[-1]["nome"] == "CLI_C_ALTO"
    assert por_lib[0]["nome"] == "CLI_C_ALTO"

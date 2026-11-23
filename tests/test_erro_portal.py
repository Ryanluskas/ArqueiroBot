from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock

import pytest
from playwright.sync_api import Error as PlaywrightError

from bot import _erro_502_do_portal
from gui import BotGUI


@pytest.mark.parametrize(
    "status, tipo, host, frame_pai, esperado",
    [
        (502, "document", "www.parceirosantander.com.br", None, True),
        (502, "document", "login.santander.com.br", None, True),
        (200, "document", "login.santander.com.br", None, False),
        (502, "script", "login.santander.com.br", None, False),
        (502, "document", "login.santander.com.br", object(), False),
        (502, "document", "login.santander.com.br.invalid", None, False),
    ],
)
def test_erro_502_na_pagina_principal_do_portal(status, tipo, host, frame_pai, esperado):
    resposta = SimpleNamespace(
        status=status,
        url=f"https://{host}/",
        request=SimpleNamespace(resource_type=tipo),
        frame=SimpleNamespace(parent_frame=frame_pai),
    )

    assert _erro_502_do_portal(resposta) is esperado


def test_erro_502_no_popup_antes_do_frame_existir():
    resposta = Mock(status=502, url="https://login.santander.com.br/auth")
    resposta.request.resource_type = "document"
    resposta.request.is_navigation_request.return_value = True
    type(resposta).frame = PropertyMock(side_effect=PlaywrightError("Frame unavailable"))

    assert _erro_502_do_portal(resposta)


def test_painel_mostra_progresso_salvo_quando_o_portal_retorna_502():
    painel = BotGUI.__new__(BotGUI)
    painel._m = {
        chave: Mock() for chave in ("Total", "Processados", "Com redução", "Sem redução", "Erros")
    }
    painel.cc_sim = Mock()
    painel.cc_nao = Mock()
    painel.cc_err = Mock()
    painel.cc_taxa = Mock()
    painel.lbl_pct = Mock()
    painel.lbl_cur = Mock()
    painel._pb = Mock()
    painel._pb.winfo_width.return_value = 200
    painel._pb.winfo_height.return_value = 8
    painel._set_status = Mock()
    painel._upd_btns = Mock()
    painel._log_client = Mock()
    painel._ilog = Mock()

    painel._handle({"type": "init_stats", "total": 255, "feitos": 114, "sim": 58, "nao": 56})
    painel._handle({"type": "portal_502"})

    painel.lbl_pct.config.assert_called_once_with(text="114 / 255  —  44%")
    painel._set_status.assert_called_once_with("Portal indisponível (502)", False)

    painel._handle({"type": "aguardando_login"})

    painel.lbl_cur.config.assert_called_with(text="Aguardando acesso ao portal...")

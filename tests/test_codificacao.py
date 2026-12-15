"""O arquivo-fonte continua legível em UTF-8?

POR QUE ISTO EXISTE
-------------------
Em 19/09/2026, o commit b1ddf6d regravou `bot.py` com o texto lido como cp1252
e escrito como UTF-8. Cada acento virou dois caracteres: "Nome PF ou Sócio"
virou "Nome PF ou SÃ³cio" — 483 sequências assim no arquivo.

O bot não quebrou: ele passou a procurar um rótulo que não existe. Como
`_digitar` engole exceção, o formulário ficava vazio, o botão "Ver produtos"
ficava desabilitado, e o clique esperava os 30 segundos inteiros. O consultor
recebia "o portal não respondeu a tempo". A última simulação boa foi às 00:02
daquele dia — duas horas e quarenta e cinco minutos antes do commit.

Um diff de 665 linhas passa por revisão sem ninguém notar acento trocado.
Um teste, não.
"""
from __future__ import annotations

import pathlib

import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent

#: Pares que só aparecem quando um texto UTF-8 foi lido como cp1252/latin-1.
#: "NÃO" e "AUTOMAÇÃO" usam "Ã" legitimamente — por isso a lista olha o
#: caractere SEGUINTE: nenhum destes segue um "Ã" em português de verdade.
MOJIBAKE = ("Ãa", "Ã¡", "Ã ", "Ã¢", "Ã£", "Ã§", "Ã©", "Ãª", "Ã­", "Ã³", "Ã´",
            "Ãµ", "Ãº", "Ã", "Ã", "Ã", "Ã", "Ã",
            "Ã", "Â ", "â")

ARQUIVOS = ("bot.py", "gui.py", "analise.py", "refinanciamento.py", "gmail_otp.py", "otp_flow.py")

#: Texto que o portal mostra e que o bot procura. Um acento errado aqui é um
#: `get_by_label` que nunca casa — e um formulário que nunca é preenchido.
ROTULOS_DO_PORTAL = ("Nome PF ou Sócio", "CPF ou CNPJ", "DDD + Celular", "Ver produtos")


@pytest.mark.parametrize("nome", ARQUIVOS)
def test_arquivo_e_utf8_valido(nome):
    caminho = RAIZ / nome
    if not caminho.is_file():
        pytest.skip(f"{nome} não existe neste checkout")
    caminho.read_bytes().decode("utf-8")      # levanta se não for


@pytest.mark.parametrize("nome", ARQUIVOS)
def test_sem_acento_duplo_encodado(nome):
    caminho = RAIZ / nome
    if not caminho.is_file():
        pytest.skip(f"{nome} não existe neste checkout")
    texto = caminho.read_text(encoding="utf-8")
    achados = {}
    for par in MOJIBAKE:
        if par in texto:
            achados[par] = f"linha {texto[:texto.index(par)].count(chr(10)) + 1}"
    assert not achados, (
        f"{nome} tem acento duplo-encodado {achados}. Alguma ferramenta leu o "
        "arquivo como cp1252 e gravou como UTF-8; todo rótulo com acento parou "
        "de casar com a tela do portal.")


@pytest.mark.parametrize("rotulo", ROTULOS_DO_PORTAL)
def test_os_rotulos_do_portal_estao_escritos_certo(rotulo):
    texto = (RAIZ / "bot.py").read_text(encoding="utf-8")
    assert rotulo in texto, (
        f"o rótulo {rotulo!r} sumiu de bot.py — o formulário do portal é "
        "procurado por esse texto exato")

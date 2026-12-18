# ArqueiroBot

Automação em Python para simular **crédito consignado em lote** no portal do
parceiro Santander. A interface desktop acompanha a execução e exporta os
resultados em planilha.

![Capa do ArqueiroBot](.github/cover.png)

[Instalação](#instalação) · [Configuração](#configuração) · [Refinanciamento](#simulações-de-refinanciamento)

## Fluxo de trabalho

1. Carregue a planilha na interface.
2. Inicie o lote e acompanhe o andamento de cada simulação.
3. Consulte os resultados nos arquivos Excel e CSV exportados.

**Stack** — Python 3, Playwright, pandas e openpyxl. A interface desktop fica em [`gui.py`](gui.py).

## Instalação

No Windows, execute `instalar.bat`. Para instalar pelo terminal, use:

```bash
pip install -r requirements.txt
playwright install
```

## Configuração
As credenciais do portal ficam em `credenciais.ini` (**não versionado**, protegido pelo `.gitignore`).
As bases de clientes (`.xlsx`/`.csv`) também ficam fora do repositório por conterem dados pessoais.

Consulte o [tutorial de configuração do Gmail](TUTORIAL-GMAIL.md) para o
fluxo de código de confirmação.

## Uso

No Windows, abra `iniciar.bat`. Pelo terminal, inicie a interface:

```bash
python gui.py
```

## Simulações de refinanciamento

O Arqueiro e a Allana usam `refinanciamento.py` para calcular os prazos de 120x e
144x com os respectivos coeficientes. O motor entrega liberação, líquido do
cliente, parte da empresa, comissão, ajuste da margem e a decisão por contrato.
Em operações com seleção explícita, use `simular_refinanciamento` com
`selecao_automatica=False` para conservar todos os contratos selecionados.

Os valores por prazo saem em `resultado_filtrado.xlsx` e `resultado_filtrado.csv`.
O prazo principal exige uma operação viável com elegibilidade confirmada. Quando
a consulta do Santander chega até a lista de contratos e não informa os prazos
elegíveis, os resultados ficam como projeções e a seleção fica pendente. Um prazo
confirmado indisponível aparece sem valores calculados. O consumidor pode fornecer
`prazos_elegiveis` quando já tem a confirmação bancária para a operação.

O arquivo de progresso preserva simulações finalizadas. Quando o lote contém
simulações da regra atual, a exportação `com_refinanciamento` usa somente as
oportunidades confirmadas dessa regra. A coluna `Versao_Calculo` identifica os
resultados novos.

## Identidade visual
Os vetores oficiais (SVGs sem dependência de fonte), ícones `.ico`/`.png`, banner OpenGraph, tokens (`design-tokens.json`) e guia de uso estão em [`assets/brand/`](assets/brand/BRAND.md).

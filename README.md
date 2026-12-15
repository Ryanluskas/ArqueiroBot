<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/arqueiro-logo-horizontal.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/brand/arqueiro-logo-horizontal-light.svg">
    <img alt="ArqueiroBot — Simulação e Liberação" src="assets/brand/arqueiro-logo-horizontal.svg" width="520">
  </picture>
</p>

# ArqueiroBot

Automação (RPA) para **simulação de crédito consignado** no portal do parceiro Santander.

Lê uma base de clientes em planilha, executa a simulação para cada um e organiza os
resultados, com interface gráfica para acompanhar a execução.

## Stack
- Python 3
- [Playwright](https://playwright.dev/python/) — automação do navegador
- pandas + openpyxl — leitura/escrita de planilhas
- GUI em `gui.py`

## Instalação
```bash
pip install -r requirements.txt
playwright install
```
Ou use o `instalar.bat` no Windows.

## Uso
```bash
python gui.py
```
Ou rode direto pelo `iniciar.bat`.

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

## Configuração
As credenciais do portal ficam em `credenciais.ini` (**não versionado**, protegido pelo `.gitignore`).
As bases de clientes (`.xlsx`/`.csv`) também ficam fora do repositório por conterem dados pessoais.

## Identidade Visual
Os vetores oficiais (SVGs sem dependência de fonte), ícones `.ico`/`.png`, banner OpenGraph, tokens (`design-tokens.json`) e guia de uso estão em [`assets/brand/`](assets/brand/BRAND.md).

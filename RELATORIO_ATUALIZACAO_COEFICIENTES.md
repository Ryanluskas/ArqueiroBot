# Atualização dos coeficientes de refinanciamento

## Escopo e checkpoint

- **ArqueiroBot** em `C:\Users\Ryyan\Downloads\arqueiro`. O checkpoint `codex/checkpoint-coeficientes-2026-12-02` aponta para `6650dfff75fce3dfdf4800b03b499ae2387b723c`.
- **AllanaBot** em `C:\Users\Ryyan\Downloads\whatsapp-simulacoes-bot`. As alterações estão em `codex/atualizacao-coeficientes`. O checkpoint `refs/checkpoints/coeficientes-2026-12-02` (`a8631a66914d306ee2e702784fa015f8244a2bf5`) inclui as edições versionadas que já estavam em andamento. O teste de matrícula ainda não versionado foi copiado para `C:\Users\Ryyan\AppData\Local\Temp\allana-coeficientes-256fb3e6-185d-4ccf-9862-14ce73f5a2b2`.
- **Botzapzap** em `C:\Users\Ryyan\Downloads\whatsapp-bot-master`. O checkpoint `refs/checkpoints/coeficientes-2026-12-02` (`640217a751f4c9179e9cf92bcf6c7be4567191c3`) inclui as edições versionadas anteriores à integração. A versão anterior de `services/contact_importer.py`, ainda sem versionamento, está em `C:\Users\Ryyan\AppData\Local\Temp\botzapzap-coeficientes-259e87b0-a2aa-40cc-b631-fb7a8957f9f7`.

As verificações usaram contratos sintéticos, planilhas e bancos temporários. Os arquivos de produção, credenciais, perfis e sessões existentes ficaram fora das alterações.

## Onde a regra antiga aparecia

- `ArqueiroBot/bot.py` tinha a constante `COEFICIENTE = 0.02100`, a função `_calcular_reducao` com `float` e um comentário de lote com `0,021`. A mesma liberação era calculada duas vezes entre a captura e a exportação.
- `AllanaBot/app/simulator.py` chamava a função antiga e somava parcelas e saldos novamente. `tests/test_cards.py` mencionava a fórmula antiga ao descrever um cenário histórico. A API do agente remoto aceitava o valor escalar desacompanhado do cálculo versionado.
- `Botzapzap/refin_import.py` e `services/contact_importer.py` importavam `Reducao_Total` e reaplicavam percentuais locais de campanhas antigas. Os dois pontos de entrada passaram a consumir os valores oficiais do prazo principal e usam as configurações legadas para os arquivos históricos.
- `bot-empresario` foi inspecionado porque consulta a presença da opção de refinanciamento no portal. Esse fluxo retorna apenas presença ou ausência da opção e não contém cálculo de liberação.
- A busca incluiu as grafias `0.021`, `0.0210`, `0.02100`, `0,021`, `2.1%` e `2,1%`. O cálculo ativo fica no motor Python. A taxa mensal lida dos contratos continua informativa. A Evolution, o painel, os templates e o agente remoto recebem as saídas desse motor.

## Implementação

- `refinanciamento.py` centraliza 120x em `Decimal("0.01800")` e 144x em `Decimal("0.01650")`. A referência é o prazo da nova operação. O motor calcula com precisão intermediária e arredonda valores finais em centavos com `ROUND_HALF_UP`.
- A seleção automática reavalia o sinal dos contratos em cada prazo e exclui liberações individuais negativas. A seleção explícita conserva as perdas dos contratos escolhidos. Cada cenário registra o motivo de inclusão ou exclusão. A margem negativa é subtraída da parcela consolidada uma vez. Parcela disponível menor ou igual a zero fica marcada como insuficiente.
- A regra comercial usa a liberação consolidada após a margem. A partir de R$ 8.000,00, 50% fica com o cliente e a comissão é 37% da parte da empresa. Abaixo do corte, em valores positivos, 62% fica com o cliente e a comissão é 15% da parte da empresa. O cliente é arredondado em centavos, a empresa recebe o saldo e a comissão é descontada da parte da empresa.
- Quando há mais de um prazo viável e confirmado, 120x tem prioridade. A diferença exibida é 144x menos 120x. Se a elegibilidade não foi informada, o cenário fica identificado como projeção pendente. Uma indisponibilidade informada omite os valores do prazo. Os campos legados de oportunidade só recebem um valor novo quando há prazo principal confirmado.
- A versão `refin-120-144-v1` acompanha novos resultados. A Allana usa `comparacao_json` para ler os dados no painel, nas exportações e no reenvio. A migração do SQLite é aditiva. O adaptador bloqueia o motor antigo e o modo remoto não aceita novos valores positivos do protocolo antigo. O progresso de lote mantém o histórico, e a lista atual de oportunidades filtra resultados da versão vigente. O cartão da Allana exibe a comparação calculada em vez da captura do portal para esses resultados.

## Resultados financeiros

- Contrato `9***05` com parcela de R$ 1.268,49 e saldo de R$ 51.231,79. A regra anterior dava R$ 9.172,50. A nova dá **R$ 19.239,88 em 120x** e R$ 25.646,39 em 144x.
- Contrato `6***10` com parcela de R$ 326,70 e saldo de R$ 13.992,36. A regra anterior dava R$ 1.564,78. A nova dá **R$ 4.157,64 em 120x** e **R$ 5.807,64 em 144x**.
- Consolidação dos dois contratos com margem zerada. O valor anterior era R$ 10.737,28. A nova regra dá **R$ 23.397,52 em 120x** e **R$ 31.454,03 em 144x**, com diferença de R$ 8.056,51.
- Com margem de −R$ 80,27, a parcela disponível cai de R$ 1.595,19 para R$ 1.514,92. A nova liberação é **R$ 18.938,07 em 120x** e R$ 26.589,18 em 144x. O código anterior ignorava a margem nesse fluxo e exibia R$ 10.737,28.
- No exemplo de R$ 18.938,07, o cliente recebe R$ 9.469,04 e a parte da empresa é R$ 9.469,03. A comissão é R$ 3.503,54 e a empresa fica com R$ 5.965,49 após a comissão.
- Em R$ 7.999,99, o cliente recebe R$ 4.959,99, a parte da empresa é R$ 3.040,00 e a comissão é R$ 456,00. Em R$ 8.000,00, as partes são R$ 4.000,00 e a comissão é R$ 1.480,00. Em R$ 8.000,01, o centavo residual vai para o cliente e a comissão permanece R$ 1.480,00.

## Arquivos alterados

- **ArqueiroBot** · `refinanciamento.py`, `bot.py`, `gui.py`, `README.md`, `tests/test_refinanciamento.py` e este relatório.
- **AllanaBot** · `agente.py`, `app/analytics.py`, `app/cards.py`, `app/db.py`, `app/jobs.py`, `app/manager.py`, `app/mensagens.py`, `app/models.py`, `app/refinanciamento.py`, `app/remote.py`, `app/simulator.py`, `app/web.py`, `dashboard/static/js/views/request-detail.js`, `ferramentas/e2e_simulado.py`, `tests/test_cards.py`, `tests/test_matricula.py`, `tests/test_refinanciamento.py`, `tests/test_remote.py` e `CHANGELOG.md`.
- **Botzapzap** · `app.py`, `refin_import.py`, `services/contact_importer.py` e `tests/test_refinanciamento_import.py`.

## Testes automatizados

- **Testes unitários e de lote do Arqueiro** · A rodada completa passou com 164 testes. A cobertura inclui os exemplos oficiais, margem, corte comercial, comissões, perdas, valores brasileiros, prazos inválidos, dados ausentes, processamento simultâneo e exportação sintética para Excel e CSV.
- **Integração Arqueiro–Allana** · Os testes específicos de comparação passaram para prazos confirmados, pendentes e indisponíveis. A integração exercitou importação do motor, texto, cartão, reenvio, API e exportações.
- **Suíte completa da Allana** · 1.409 aprovados, 1 ignorado e 4 falhas reproduzidas no checkpoint anterior. Duas envolvem o texto de pendência de matrícula e duas abrangem a codificação ou expectativa de texto em mensagens históricas de entrega e reenvio. Os testes de cálculo e integração da mudança passaram.
- **Botzapzap** · A suíte completa passou com 34 testes. Os testes de importação cobriram Excel, CSV, registros históricos misturados a resultados novos, prazos pendentes ou indisponíveis e preservação do líquido oficial após alterações nas configurações de campanha.

## Integração com Evolution simulada

Os 11 cenários passaram. A Allana rodou em processo separado com webhook HTTP, fila, banco SQLite temporário, agente remoto com o motor do Arqueiro e uma Evolution local simulada. Foram verificadas a imagem e a resposta em texto com os valores dos dois prazos, a citação, as respostas simultâneas, o reenvio diante de 429 e 503, o reinício e a proteção contra duplicatas em entregas incertas.

## Erros corrigidos durante a validação

- A janela desktop do ambiente de integração encerrou o processo antes dos cenários longos. O processo de teste passou a rodar com `DESKTOP_MODE=false` e completou a bateria.
- A aplicação web do Botzapzap não iniciava por falta da importação de `Optional`. A importação foi restaurada e a suíte completa voltou a executar.
- Auditoria da comissão de R$ 18.938,07 confirmou R$ 3.503,54. A expectativa inicial do teste trazia R$ 3.503,94 e foi corrigida.

## Status operacional e limitações

O ArqueiroBot, o AllanaBot e o importador do Botzapzap estão atualizados nos diretórios locais. Falta confirmar a elegibilidade por prazo com uma fonte explícita do Santander e validar o resultado no WhatsApp em uma instância e grupo de teste autorizados. A coleta atual entrega contratos e margem. Enquanto o banco não informar a elegibilidade, os valores aparecem como projeções pendentes e ficam fora da seleção automática. Nenhuma mensagem de teste foi enviada a clientes e a atualização ainda não foi publicada.

## Rollback

1. Pare o processamento e deixe entregas em andamento registradas no SQLite. Guarde cópias dos arquivos locais modificados e dos resultados produzidos após a atualização.
2. Restaure apenas os arquivos versionados listados acima a partir do checkpoint do respectivo repositório. Confira primeiro o diff contra cada checkpoint e revise alterações locais posteriores. Recupere `tests/test_matricula.py` na Allana e `services/contact_importer.py` no Botzapzap a partir das cópias locais indicadas. Mova os arquivos novos para o backup.
3. Volte o Arqueiro, a Allana e o agente remoto para a mesma geração do protocolo antes de retomar a fila. Preserve o SQLite e o progresso do lote. A coluna nova do SQLite pode ficar no banco durante o rollback.

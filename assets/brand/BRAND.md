# ArqueiroBot — Manual de Identidade Visual

> **Ecossistema RavenBot** · Sub-marca operacional: *Simulação e Liberação*

---

## 1. Conceito da Marca

O símbolo principal (**Escudo Arco Tech**) harmoniza o **ArqueiroBot** à família **RavenBot** por meio do escudo pentagonal em obsidiana com borda esmeralda, abrigando um arco recurvo geométrico em prata platina atravessado por uma flecha esmeralda a `45°` — representando precisão algorítmica, velocidade de análise e liberação de crédito consignado.

Para tamanhos reduzidos (`16 px` a `32 px`), o **Micro-Símbolo Simples** (`arqueiro-symbol-simple.svg`) remove o escudo externo e amplia a espessura ótica do arco e da flecha, mantendo leitura nítida em favicons e ícones compactos.

---

## 2. Paleta Oficial

| Token | Nome | HEX | RGB | Uso |
|---|---|---|---|---|
| `primary` | **Esmeralda Arqueiro** | `#10B981` | `16, 185, 129` | Borda do escudo, flecha, palavra `BOT` (dark) |
| `primaryLight` | **Esmeralda Brilho** | `#34D399` | `52, 211, 153` | Faceta iluminada da flecha e topo do gradiente |
| `primaryDark` | **Esmeralda Profundo** | `#047857` | `4, 120, 87` | Sombra da flecha e base do gradiente |
| `primaryAccessibleLightBg` | **Esmeralda Claro (AA)** | `#059669` | `5, 150, 105` | Palavra `BOT` sobre fundos claros |
| `bgObsidian` | **Obsidiana Base** | `#0B0B0F` | `11, 11, 15` | Fundo principal dark UI e versão mono preta |
| `bgShield` | **Obsidiana Escudo** | `#101014` | `16, 16, 20` | Preenchimento do escudo e wordmark em fundo claro |
| `silverText` | **Platina Texto** | `#E4E4E7` | `228, 228, 231` | Palavra `ARQUEIRO` (dark) e lâminas claras |
| `silverMid` | **Platina Subtítulo** | `#A1A1AA` | `161, 161, 170` | Tagline `SIMULAÇÃO E LIBERAÇÃO` (dark) |

---

## 3. Versões Aprovadas e Arquivos (`assets/brand/`)

Todos os arquivos `.svg` possuem tipografia **100% convertida em curvas (`<path>`)**, sem dependência de fontes instaladas no sistema.

| Arquivo | Aplicação |
|---|---|
| `arqueiro-logo-horizontal.svg` / `.png` | Cabeçalhos, README (dark mode) e barras horizontais |
| `arqueiro-logo-horizontal-light.svg` | Cabeçalhos e README em tema claro (`prefers-color-scheme: light`) |
| `arqueiro-logo-principal.svg` | Apresentações, telas de splash e material vertical |
| `arqueiro-symbol.svg` | Emblema completo (`≥ 40 px`), badge da GUI e avatares |
| `arqueiro-symbol-simple.svg` | Micro-marca (`16–32 px`) sem escudo para alta legibilidade |
| `arqueiro-mono-black.svg` | Aplicação monocromática 1 cor sobre fundos claros |
| `arqueiro-mono-white.svg` | Aplicação monocromática 1 cor sobre fundos escuros |
| `arqueiro.ico` | Ícone multi-resolução Windows (`16, 32, 48, 256 px`) |
| `arqueiro-icon-{16..1024}.png` | PNGs transparentes para UI, desktop e web |
| `arqueiro-og-banner.png` | Banner social / preview OpenGraph (`1200×630`) |
| `design-tokens.json` | Tokens de cor, tipografia e tamanhos mínimos em JSON |

---

## 4. Área de Respiro, Tamanhos Mínimos e Uso Incorreto

- **Área de respiro mínima**: mantenha ao menos **20% da largura do escudo** livre ao redor da marca.
- **Tamanhos mínimos**:
  - Escudo completo (`arqueiro-symbol.svg`): **`40 px`** de altura.
  - Micro-símbolo (`arqueiro-symbol-simple.svg`): **`16 px`** de altura.
  - Lockup horizontal (`arqueiro-logo-horizontal.svg`): **`180 px`** de largura.
- **Uso incorreto (proibido)**:
  - Não distorcer proporções nem aplicar sombras projetadas / brilhos neon externos.
  - Não substituir a cor esmeralda por outra cor fora da paleta sem motivo semântico.
  - Não usar o escudo detalhado abaixo de `32 px` quando o micro-símbolo simples estiver disponível.
  - Não usar `arqueiro-logo-horizontal.svg` (texto claro) sobre fundo branco — use `arqueiro-logo-horizontal-light.svg`.

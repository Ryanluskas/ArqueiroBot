"""
gui.py — ArqueiroBot | Interface Profissional Dark UI
"""

from __future__ import annotations

import configparser
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from decimal import Decimal
from tkinter import filedialog, messagebox, ttk

import pandas as pd

import analise
import bot

# ═══════════════════════════ PALETA DARK + VERMELHO ═══════════════════════════
R      = "#EC0000"   # vermelho Santander (acento principal)
R_HI   = "#ff2f2f"   # vermelho hover
R_DK   = "#5a0000"   # dot pulsante apagado
R_SEL  = "#3a151b"   # seleção na tabela

GRN    = "#3ddc84"   # sucesso / S / oportunidade
GRN_DK = "#102d20"
TEAL   = "#2dd4bf"   # classificação A
ORG    = "#ffb01f"   # aviso / B / margem insuficiente
ORG_DK = "#332407"
BLU    = "#60a5fa"   # info / pendente
BLU_DK = "#14233b"
ERR    = "#ff5b5b"   # erro
ERR_DK = "#361418"

WHT  = "#f4f4f7"     # texto principal
GRY  = "#a0a0ae"     # texto secundário
GRY2 = "#5a5a68"     # texto mudo / labels
BDR  = "#272733"     # bordas e divisores

SB  = "#0d0d13"      # sidebar bg
MN  = "#13131a"      # main bg
CD  = "#1a1a24"      # card bg
CD2 = "#222230"      # card hover / header tabela
LG  = "#0a0a0f"      # log bg
IP  = "#101017"      # input bg

FONT      = "Segoe UI"
FONT_MONO = "Consolas"


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _fmt_duracao(segundos: float | None) -> str:
    if segundos is None:
        return "—"
    total = max(int(round(segundos)), 0)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _fmt_pct(valor: float | None) -> str:
    if valor is None:
        return "—%"
    if float(valor).is_integer():
        return f"{int(valor)}%"
    return f"{valor:.1f}%".replace(".", ",")


def _round_rect(c: tk.Canvas, x1, y1, x2, y2, r, **kw):
    """Polígono suave = retângulo de cantos arredondados."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return c.create_polygon(pts, smooth=True, **kw)


def _open_path(path: str):
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


def _pasta_bot() -> str:
    """Pasta onde o bot.py mora — nunca o diretório atual."""
    try:
        return os.path.dirname(os.path.abspath(bot.__file__))
    except Exception:
        return os.path.dirname(os.path.abspath(__file__))


def _arq_bot(nome: str) -> str:
    return os.path.join(_pasta_bot(), nome)


def _resumo_prazos(comparacao: dict) -> str:
    resumos = []
    for prazo, simulacao in comparacao.get("simulacoes", {}).items():
        valor = simulacao.get("liberacao")
        if simulacao.get("elegibilidade") == "indisponivel":
            texto = "indisponível"
        elif simulacao.get("situacao") == "dados_incompletos":
            texto = "dados incompletos"
        elif simulacao.get("situacao") == "parcela_insuficiente":
            texto = f"parcela insuficiente ({analise.formatar_moeda_br(valor)})"
        elif valor is None:
            texto = "sem liberação"
        else:
            texto = analise.formatar_moeda_br(valor)
            if simulacao.get("elegibilidade") == "pendente":
                texto += " (a confirmar)"
        resumos.append(f"{prazo}x {texto}")
    if comparacao.get("diferenca") is not None:
        resumos.append(f"Dif. {analise.formatar_moeda_br(comparacao['diferenca'])}")
    return " · ".join(resumos)


# ═══════════════════════════ FILTRO & ORDENAÇÃO (TESTÁVEL) ════════════════════
def filtrar_e_ordenar_analises(
    analises: list[dict],
    *,
    busca: str = "",
    classificacao: str = "Todas",
    status: str = "Todos",
    margem_min: str = "",
    taxa_min: str = "",
    prazo_rest_min: str = "",
    liberacao_min: str = "",
    ordenar_por: str = "Mais vantajosos (S→C)",
    reverso: bool = False,
) -> list[dict]:
    """Filtra e ordena a lista de análises de clientes conforme os critérios da aba Resultados."""
    termo = (busca or "").strip().lower()
    margem_min_dec = analise.ler_moeda_opcional(margem_min)
    taxa_min_dec = analise.ler_taxa_mensal(taxa_min) if (taxa_min or "").strip() else None
    if taxa_min_dec is None and (taxa_min or "").strip():
        try:
            taxa_min_dec = Decimal(str(taxa_min).strip().replace(",", "."))
        except Exception:
            taxa_min_dec = None
    prazo_min_int = analise.ler_inteiro_opcional(prazo_rest_min)
    lib_min_dec = analise.ler_moeda_opcional(liberacao_min)

    filtrados: list[dict] = []
    for a in analises:
        if termo:
            alvo = f"{a.get('nome', '')} {a.get('cpf', '')}".lower()
            if termo not in alvo:
                continue

        cl = a.get("classificacao", "")
        if classificacao == "S e A":
            if cl not in ("S", "A"):
                continue
        elif classificacao != "Todas":
            if cl != classificacao:
                continue

        st = a.get("status_operacional", "")
        if status == "Oportunidade 120x":
            if not a.get("oportunidade_120x"):
                continue
        elif status == "Oportunidade 144x":
            if not a.get("oportunidade_144x"):
                continue
        elif status != "Todos":
            if st != status:
                continue

        if margem_min_dec is not None:
            m = a.get("margem_dec")
            if m is None or m < margem_min_dec:
                continue

        if taxa_min_dec is not None:
            tx = a.get("taxa_media")
            if tx is None or tx < taxa_min_dec:
                continue

        if prazo_min_int is not None:
            pr = a.get("parcelas_restantes_max")
            if pr is None or pr < prazo_min_int:
                continue

        if lib_min_dec is not None:
            lb = a.get("liberacao_melhor")
            if lb is None or lb < lib_min_dec:
                continue

        filtrados.append(a)

    def _key_vantagem(a: dict):
        cl_ord = analise.ORDEM_CLASSIFICACAO.get(a.get("classificacao", ""), 9)
        score = float(a.get("score_vantagem") or 0.0)
        lib = float(a.get("liberacao_melhor") or -1e9)
        return (cl_ord, -score, -lib, a.get("nome", ""))

    def _num_desc(val) -> float:
        if val is None:
            return float("-inf")
        return float(val)

    if ordenar_por == "Mais vantajosos (S→C)":
        filtrados.sort(key=_key_vantagem, reverse=reverso)
    elif ordenar_por == "Liberação 120x":
        filtrados.sort(
            key=lambda a: (_num_desc(a.get("liberacao_120x")), -analise.ORDEM_CLASSIFICACAO.get(a.get("classificacao", ""), 9)),
            reverse=not reverso,
        )
    elif ordenar_por == "Liberação 144x":
        filtrados.sort(
            key=lambda a: (_num_desc(a.get("liberacao_144x")), -analise.ORDEM_CLASSIFICACAO.get(a.get("classificacao", ""), 9)),
            reverse=not reverso,
        )
    elif ordenar_por == "Maior taxa":
        filtrados.sort(key=lambda a: _num_desc(a.get("taxa_media")), reverse=not reverso)
    elif ordenar_por == "Prazo restante":
        filtrados.sort(key=lambda a: _num_desc(a.get("parcelas_restantes_max")), reverse=not reverso)
    elif ordenar_por == "Margem":
        filtrados.sort(key=lambda a: _num_desc(a.get("margem_dec")), reverse=not reverso)
    elif ordenar_por == "Contratos":
        filtrados.sort(key=lambda a: int(a.get("qtd_contratos") or 0), reverse=not reverso)
    elif ordenar_por == "Total parcelas":
        filtrados.sort(key=lambda a: _num_desc(a.get("soma_parcelas_total")), reverse=not reverso)
    elif ordenar_por == "Status":
        filtrados.sort(key=lambda a: (a.get("status_operacional", ""), a.get("nome", "")), reverse=reverso)
    elif ordenar_por == "Nome (A-Z)":
        filtrados.sort(key=lambda a: a.get("nome", "").lower(), reverse=reverso)

    return filtrados


# ═══════════════════════════ WIDGETS BASE ═════════════════════════════════════
class RCard(tk.Canvas):
    """Superfície com cantos arredondados e borda sutil. Use `.body` (Frame) para o conteúdo."""

    def __init__(self, parent, bg=CD, border=BDR, radius=12, pad=12, parent_bg=None, **kw):
        super().__init__(parent, bd=0, highlightthickness=0,
                         bg=parent_bg or parent.cget("bg"), **kw)
        self._bg = bg
        self._border = border
        self._radius = radius
        self._pad = pad
        self.body = tk.Frame(self, bg=bg)
        self._win = self.create_window(pad, pad, anchor="nw", window=self.body)
        self.bind("<Configure>", self._redraw)

    def _redraw(self, _ev=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("rc")
        _round_rect(self, 0, 0, w, h, self._radius,
                    fill=self._bg, outline=self._border, width=1, tags="rc")
        self.tag_lower("rc")
        self.itemconfigure(
            self._win,
            width=max(w - 2 * self._pad, 1),
            height=max(h - 2 * self._pad, 1),
        )


class RButton(tk.Canvas):
    """Botão com cantos arredondados + hover + estado habilitado/desabilitado."""

    def __init__(self, parent, text, command, bg, fg=WHT, hover=None,
                 radius=10, font=(FONT, 10, "bold"), height=38, parent_bg=None):
        super().__init__(parent, height=height, bd=0, highlightthickness=0,
                         bg=parent_bg or parent.cget("bg"), cursor="hand2")
        self._bg = bg
        self._hover = hover or bg
        self._fg = fg
        self._radius = radius
        self._text = text
        self._font = font
        self._command = command
        self._enabled = True
        self._rect = None
        self._lbl = None
        self.bind("<Configure>", self._draw)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", lambda _e: self._paint(self._hover if self._enabled else CD2))
        self.bind("<Leave>", lambda _e: self._paint(self._bg if self._enabled else CD2))

    def _on_click(self, _ev=None):
        if self._enabled and self._command:
            self._command()

    def _draw(self, _ev=None):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 2 or h <= 2:
            return
        fill = self._bg if self._enabled else CD2
        fg = self._fg if self._enabled else GRY2
        self._rect = _round_rect(self, 0, 0, w, h, self._radius, fill=fill, outline="")
        self._lbl = self.create_text(w // 2, h // 2, text=self._text, fill=fg, font=self._font)

    def _paint(self, color):
        if self._rect is not None:
            self.itemconfigure(self._rect, fill=color)

    def set_enabled(self, enabled: bool):
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if self._enabled else "arrow")
        self._draw()

    def set(self, text=None, bg=None, hover=None, fg=None):
        if text is not None:
            self._text = text
        if bg is not None:
            self._bg = bg
        if hover is not None:
            self._hover = hover
        if fg is not None:
            self._fg = fg
        self._draw()


# ═══════════════════════════ MAIN CLASS ═══════════════════════════════════════
class BotGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("ArqueiroBot — Consignado Santander")
        self._brand_window_icon = None
        self._brand_badge_img = None
        try:
            ico_path = _arq_bot(os.path.join("assets", "brand", "arqueiro.ico"))
            if os.path.exists(ico_path):
                self.root.iconbitmap(ico_path)
            else:
                png_ico = _arq_bot(os.path.join("assets", "brand", "arqueiro-icon-64.png"))
                if os.path.exists(png_ico):
                    self._brand_window_icon = tk.PhotoImage(file=png_ico)
                    self.root.iconphoto(True, self._brand_window_icon)
        except Exception:
            pass
        self.root.configure(bg=MN)
        self.root.geometry("1240x760")
        self.root.minsize(1040, 660)

        self._running = False
        self._paused = False
        self._modo_atual = "continuar"
        self._dot_on = True
        self._total = 0
        self._bot_thread = None

        self._df_atual = pd.DataFrame()
        self._analises: list[dict] = []
        self._analises_visiveis: list[dict] = []
        self._metricas: dict = {}
        self._telemetria: dict = {}
        self._etapa_atual = "Aguardando início"
        self._cliente_atual_txt = "—"
        self._ultimo_concluido = None
        self._tempo_decorrido_base = 0.0
        self._tick_ativo_inicio: float | None = None
        self._ord_col_reverso = False
        self._ord_col_atual = "Mais vantajosos (S→C)"

        self._log_entries: list[tuple[str, str, str]] = []
        self._log_filtro = "TODOS"
        self._log_filter_lbls: dict[str, tk.Label] = {}

        self._otp_vars: list[tk.StringVar] = [tk.StringVar() for _ in range(6)]
        self._otp_entries: list[tk.Entry] = []

        self._gmail_ocupado = False
        self._gmail_thread = None

        try:
            from coreguard import CoreGuard
            self.guard = CoreGuard(
                product="arqueiro_bot",
                server_url=os.getenv("COREGUARD_SERVER_URL", "http://127.0.0.1:8800"),
                config_dir=_pasta_bot(),
                auto_background_refresh=True,
            )
        except Exception:
            self.guard = None

        self._configure_styles()
        self._build()
        self._carregar_estado_inicial()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._tick_dot()
        self._tick_clock()
        self._poll()

    def _configure_styles(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "Arqueiro.Treeview",
            background="#14141c",
            foreground=WHT,
            fieldbackground="#14141c",
            bordercolor=BDR,
            borderwidth=0,
            rowheight=30,
            font=(FONT, 9),
        )
        style.map(
            "Arqueiro.Treeview",
            background=[("selected", R_SEL)],
            foreground=[("selected", WHT)],
        )
        style.configure(
            "Arqueiro.Treeview.Heading",
            background=CD2,
            foreground=GRY,
            bordercolor=BDR,
            borderwidth=1,
            relief="flat",
            font=(FONT, 9, "bold"),
            padding=(8, 6),
        )
        style.map(
            "Arqueiro.Treeview.Heading",
            background=[("active", "#2b2b3a")],
            foreground=[("active", WHT)],
        )
        style.configure(
            "Arqueiro.TCombobox",
            fieldbackground=IP,
            background=CD2,
            foreground=WHT,
            arrowcolor=GRY,
            bordercolor=BDR,
            lightcolor=BDR,
            darkcolor=BDR,
            selectbackground=R_SEL,
            selectforeground=WHT,
        )
        style.map(
            "Arqueiro.TCombobox",
            fieldbackground=[("readonly", IP)],
            foreground=[("readonly", WHT)],
        )

    # ═══════════════════════════ BUILD ════════════════════════════════════════
    def _build(self):
        sb = tk.Frame(self.root, bg=SB, width=272)
        sb.pack(side="left", fill="y")
        sb.pack_propagate(False)
        self._sb = sb

        tk.Frame(self.root, bg=BDR, width=1).pack(side="left", fill="y")

        mn = tk.Frame(self.root, bg=MN)
        mn.pack(side="right", fill="both", expand=True)
        self._mn = mn

        self._build_sidebar()
        self._build_main()

    # ─────────────────────────── SIDEBAR ──────────────────────────────────────
    def _build_sidebar(self):
        s = self._sb

        hdr = tk.Frame(s, bg=SB)
        hdr.pack(fill="x", padx=16, pady=(18, 4))

        badge_loaded = False
        try:
            badge_path = _arq_bot(os.path.join("assets", "brand", "arqueiro-icon-40.png"))
            if os.path.exists(badge_path):
                self._brand_badge_img = tk.PhotoImage(file=badge_path)
                tk.Label(
                    hdr, image=self._brand_badge_img, bg=SB, bd=0, highlightthickness=0,
                ).pack(side="left", padx=(0, 10))
                badge_loaded = True
        except Exception:
            badge_loaded = False
        if not badge_loaded:
            badge = tk.Canvas(hdr, width=40, height=40, bg=SB, bd=0, highlightthickness=0)
            badge.pack(side="left", padx=(0, 10))
            _round_rect(badge, 0, 0, 40, 40, 11, fill=R, outline="")
            badge.create_text(20, 20, text="A", font=(FONT, 16, "bold"), fill="white")

        col = tk.Frame(hdr, bg=SB)
        col.pack(side="left", fill="y")
        tk.Label(col, text="ArqueiroBot", bg=SB, fg=WHT,
                 font=(FONT, 13, "bold")).pack(anchor="w")
        tk.Label(col, text="Consignado Santander", bg=SB, fg=GRY,
                 font=(FONT, 9)).pack(anchor="w")

        self._sep(s, pady=12)

        self._slabel(s, "SESSÃO DO BOT")
        pill = RCard(s, bg=CD, radius=10, pad=10, height=38, parent_bg=SB)
        pill.pack(fill="x", padx=16, pady=(2, 0))
        pb = pill.body
        self._dot = tk.Label(pb, text="●", bg=CD, fg=GRY2, font=(FONT, 10))
        self._dot.pack(side="left", padx=(2, 6))
        self._status_txt = tk.Label(pb, text="Parado", bg=CD, fg=GRY,
                                     font=(FONT, 10, "bold"))
        self._status_txt.pack(side="left")

        self._sep(s, pady=12)

        self._slabel(s, "RESUMO DO LOTE")
        prog = RCard(s, bg=CD, radius=12, pad=12, height=188, parent_bg=SB)
        prog.pack(fill="x", padx=16, pady=(2, 0))

        self._m: dict[str, tk.Label] = {}
        for lbl, color in [
            ("Total", WHT),
            ("Processados", WHT),
            ("Aguardando", BLU),
            ("Com oportunidade", GRN),
            ("Pendentes", ORG),
            ("Erros", ERR),
        ]:
            self._m[lbl] = self._mrow(prog.body, lbl, "0", color)

        self._sep(s, pady=12)

        self.btn_main = RButton(
            s, text="▶   Iniciar bot", command=self._primary,
            bg=R, hover=R_HI, fg=WHT, height=40, parent_bg=SB,
        )
        self.btn_main.pack(fill="x", padx=16, pady=(0, 8))

        self.btn_reproc = RButton(
            s, text="↻   Reprocessar erros/pend.",
            command=lambda: self._do_start(modo="reprocessar_falhas"),
            bg=CD, hover=CD2, fg=WHT, height=34, font=(FONT, 9, "bold"),
            parent_bg=SB,
        )
        self.btn_reproc.pack(fill="x", padx=16, pady=(0, 8))

        self.btn_stop = RButton(
            s, text="■   Parar", command=self._stop,
            bg=CD, hover=CD2, fg=GRY, height=34, font=(FONT, 9, "bold"),
            parent_bg=SB,
        )
        self.btn_stop.pack(fill="x", padx=16)

        self._sep(s, pady=12)
        self._build_otp(s)

    def _sep(self, p, pady=14):
        tk.Frame(p, bg=BDR, height=1).pack(fill="x", padx=16, pady=pady)

    def _slabel(self, p, text: str):
        tk.Label(p, text=text, bg=SB, fg=GRY2,
                 font=(FONT, 8, "bold"), anchor="w").pack(fill="x", padx=16, pady=(0, 6))

    def _mrow(self, p, label: str, val: str, color: str) -> tk.Label:
        row = tk.Frame(p, bg=CD)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, bg=CD, fg=GRY, font=(FONT, 9), anchor="w").pack(side="left")
        lbl = tk.Label(row, text=val, bg=CD, fg=color, font=(FONT_MONO, 11, "bold"))
        lbl.pack(side="right")
        return lbl

    def _build_otp(self, p):
        self._slabel(p, "CÓDIGO OTP")
        box = RCard(p, bg=CD, radius=12, pad=10, height=110, parent_bg=SB)
        box.pack(fill="x", padx=16)
        b = box.body

        row = tk.Frame(b, bg=CD)
        row.pack()

        vcmd = (self.root.register(lambda s: len(s) <= 1), "%P")
        for i in range(6):
            e = tk.Entry(
                row, textvariable=self._otp_vars[i],
                width=2, font=(FONT_MONO, 15, "bold"),
                bg=IP, fg=WHT, insertbackground=R,
                relief="flat", bd=0, justify="center",
                highlightthickness=1, highlightbackground=BDR, highlightcolor=R,
                validate="key", validatecommand=vcmd,
            )
            e.pack(side="left", padx=2, pady=(2, 8), ipady=6)
            e.bind("<KeyRelease>", lambda ev, i=i: self._otp_key(ev, i))
            e.bind("<BackSpace>", lambda ev, i=i: self._otp_back(ev, i))
            e.bind("<Return>", lambda _ev: self._send_otp())
            e.bind("<Control-v>", self._otp_paste)
            e.bind("<Control-V>", self._otp_paste)
            self._otp_entries.append(e)

        RButton(b, text="Confirmar OTP", command=self._send_otp,
                bg=R, hover=R_HI, fg=WHT, height=34,
                font=(FONT, 9, "bold"), parent_bg=CD).pack(fill="x")

    def _otp_paste(self, _ev=None):
        try:
            clip = self.root.clipboard_get().strip()
        except Exception:
            return "break"
        digitos = "".join(ch for ch in clip if ch.isdigit())[:6]
        if len(digitos) == 6:
            for i, ch in enumerate(digitos):
                self._otp_vars[i].set(ch)
            self._otp_entries[-1].focus()
        return "break"

    # ─────────────────────────── MAIN TABS ────────────────────────────────────
    def _build_main(self):
        m = self._mn

        tb = tk.Frame(m, bg=MN)
        tb.pack(fill="x", padx=16, pady=(6, 0))
        tk.Frame(m, bg=BDR, height=1).pack(fill="x")

        self._tab_lbls: dict[str, tk.Label] = {}
        self._tab_inds: dict[str, tk.Frame] = {}
        self._cur_tab = "Painel"

        for name in ("Painel", "Resultados", "Configurações"):
            c = tk.Frame(tb, bg=MN)
            c.pack(side="left")
            lbl = tk.Label(
                c, text=name, bg=MN,
                fg=WHT if name == "Painel" else GRY,
                font=(FONT, 11, "bold" if name == "Painel" else "normal"),
                padx=16, pady=10, cursor="hand2",
            )
            lbl.pack()
            lbl.bind("<Button-1>", lambda _ev, n=name: self._tab(n))
            lbl.bind("<Enter>", lambda _ev, n=name: self._tab_hover(n, True))
            lbl.bind("<Leave>", lambda _ev, n=name: self._tab_hover(n, False))
            ind = tk.Frame(c, bg=R if name == "Painel" else MN, height=2)
            ind.pack(fill="x")
            self._tab_lbls[name] = lbl
            self._tab_inds[name] = ind

        self._content = tk.Frame(m, bg=MN)
        self._content.pack(fill="both", expand=True)
        self._build_painel()
        self._build_resultados()
        self._build_config()
        self._painel.pack(fill="both", expand=True)

    def _tab_hover(self, name: str, on: bool):
        if name == self._cur_tab:
            return
        self._tab_lbls[name].config(fg=WHT if on else GRY)

    def _tab(self, name: str):
        for n in ("Painel", "Resultados", "Configurações"):
            active = n == name
            self._tab_lbls[n].config(
                fg=WHT if active else GRY,
                font=(FONT, 11, "bold" if active else "normal"),
            )
            self._tab_inds[n].config(bg=R if active else MN)
        self._painel.pack_forget()
        self._resultados.pack_forget()
        self._config_tab.pack_forget()
        self._cur_tab = name
        {"Painel": self._painel,
         "Resultados": self._resultados,
         "Configurações": self._config_tab}[name].pack(fill="both", expand=True)
        if name == "Resultados":
            self._aplicar_filtros_tabela()
        elif name == "Configurações":
            self._cfg_atualizar_acesso()
            self._cfg_atualizar_gmail()

    # ─────────────────────────── ABA PAINEL ───────────────────────────────────
    def _build_painel(self):
        f = tk.Frame(self._content, bg=MN)
        self._painel = f

        # ── Linha 1: Operação e Taxas ──
        row1 = tk.Frame(f, bg=MN)
        row1.pack(fill="x", padx=16, pady=(14, 0))
        self._cards: dict[str, tuple[tk.Label, tk.Label]] = {}

        defs_row1 = [
            ("total", "Total de clientes", "0", "base carregada", WHT),
            ("processados", "Processados", "0", "0% do lote", WHT),
            ("aguardando", "Aguardando", "0", "na fila", BLU),
            ("sucesso_tecnico", "Sucesso técnico", "—%", "0 / 0 válidos", TEAL),
            ("aproveitamento", "Aproveitamento", "—%", "0 oportun. / 0 válidos", GRN),
        ]
        for idx, (key, title, val, sub, color) in enumerate(defs_row1):
            self._cards[key] = self._metric_card(
                row1, title, val, sub, color,
                first=(idx == 0), last=(idx == len(defs_row1) - 1),
            )

        # ── Linha 2: Funil e Diagnóstico ──
        row2 = tk.Frame(f, bg=MN)
        row2.pack(fill="x", padx=16, pady=(10, 0))

        defs_row2 = [
            ("opp_120x", "Oportunidade 120x", "0", "coef. 0,01800", GRN),
            ("opp_144x", "Oportunidade 144x", "0", "coef. 0,01650", GRN),
            ("sem_oportunidade", "Sem oportunidade", "0", "sem liberação", GRY),
            ("sem_contratos", "Sem contratos", "0", "sem refinanciável", GRY),
            ("margem_insuf", "Margem insuficiente", "0", "limite -R$ 50,00", ORG),
            ("erros_pend", "Erros / Pendentes", "0", "Erros: 0 · Pend.: 0", ERR),
        ]
        for idx, (key, title, val, sub, color) in enumerate(defs_row2):
            self._cards[key] = self._metric_card(
                row2, title, val, sub, color,
                first=(idx == 0), last=(idx == len(defs_row2) - 1),
            )

        # Aliases de compatibilidade legados
        self.cc_sim = self._cards["opp_120x"][0]
        self.cc_nao = self._cards["sem_oportunidade"][0]
        self.cc_err = self._cards["erros_pend"][0]
        self.cc_taxa = self._cards["aproveitamento"][0]

        # ── Painel de Execução em Tempo Real ──
        pg = RCard(f, bg=CD, radius=12, pad=14, height=162, parent_bg=MN)
        pg.pack(fill="x", padx=16, pady=12)
        body = pg.body

        pg_top = tk.Frame(body, bg=CD)
        pg_top.pack(fill="x")
        tk.Label(pg_top, text="EXECUÇÃO EM TEMPO REAL", bg=CD, fg=GRY2,
                 font=(FONT, 8, "bold")).pack(side="left")
        self.lbl_pct = tk.Label(pg_top, text="0 / 0  —  0%",
                                 bg=CD, fg=WHT, font=(FONT_MONO, 10, "bold"))
        self.lbl_pct.pack(side="right")

        self._pb = tk.Canvas(body, height=8, bg=CD, bd=0, highlightthickness=0)
        self._pb.pack(fill="x", pady=(8, 8))
        self._pb.bind("<Configure>", self._pb_track)

        self.lbl_cur = tk.Label(
            body, text="Cliente atual: aguardando início  ·  Etapa: —",
            bg=CD, fg=WHT, font=(FONT, 9, "bold"), anchor="w",
        )
        self.lbl_cur.pack(fill="x")

        self.lbl_last = tk.Label(
            body, text="Último concluído: nenhum registro processado nesta base.",
            bg=CD, fg=GRY, font=(FONT, 9), anchor="w",
        )
        self.lbl_last.pack(fill="x", pady=(2, 8))

        # Faixa de 4 métricas de tempo/velocidade
        strip = tk.Frame(body, bg=IP, highlightbackground=BDR, highlightthickness=1)
        strip.pack(fill="x")
        self._tele_lbls: dict[str, tk.Label] = {}
        for i, (tkey, tlabel) in enumerate([
            ("cph", "Clientes / hora"),
            ("media", "Tempo médio / cliente"),
            ("decorrido", "Tempo decorrido"),
            ("eta", "Previsão de conclusão"),
        ]):
            cell = tk.Frame(strip, bg=IP, padx=10, pady=6)
            cell.pack(side="left", fill="x", expand=True)
            if i > 0:
                tk.Frame(strip, bg=BDR, width=1).pack(side="left", fill="y", pady=4)
            tk.Label(cell, text=tlabel.upper(), bg=IP, fg=GRY2,
                     font=(FONT, 7, "bold"), anchor="w").pack(anchor="w")
            val_lbl = tk.Label(cell, text="—", bg=IP, fg=WHT,
                               font=(FONT_MONO, 10, "bold"), anchor="w")
            val_lbl.pack(anchor="w")
            self._tele_lbls[tkey] = val_lbl

        # ── Log de Execução com níveis ──
        lo = RCard(f, bg=LG, radius=12, pad=12, parent_bg=MN)
        lo.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        lb = lo.body

        lh = tk.Frame(lb, bg=LG)
        lh.pack(fill="x", pady=(0, 6))
        tk.Label(lh, text="LOG DE EXECUÇÃO", bg=LG, fg=GRY2,
                 font=(FONT, 8, "bold")).pack(side="left", padx=(0, 12))

        for lvl in ("TODOS", "INFO", "SUCESSO", "AVISO", "ERRO"):
            fl = tk.Label(
                lh, text=lvl, bg=CD2 if lvl == "TODOS" else LG,
                fg=WHT if lvl == "TODOS" else GRY,
                font=(FONT, 8, "bold"), padx=8, pady=2, cursor="hand2",
            )
            fl.pack(side="left", padx=2)
            fl.bind("<Button-1>", lambda _e, l=lvl: self._set_log_filtro(l))
            self._log_filter_lbls[lvl] = fl

        clr = tk.Label(lh, text="LIMPAR", bg=LG, fg=GRY2,
                       font=(FONT, 8, "bold"), cursor="hand2", padx=6)
        clr.pack(side="right")
        clr.bind("<Button-1>", lambda _e: self._clear_log())
        clr.bind("<Enter>", lambda _e: clr.config(fg=R))
        clr.bind("<Leave>", lambda _e: clr.config(fg=GRY2))

        wrap = tk.Frame(lb, bg=LG)
        wrap.pack(fill="both", expand=True)

        self.log = tk.Text(
            wrap, bg=LG, fg=GRY, font=(FONT_MONO, 9),
            relief="flat", bd=0, highlightthickness=0,
            insertbackground=GRY, state="disabled", wrap="none",
            padx=4, pady=4, spacing1=2,
        )
        vsb = tk.Scrollbar(
            wrap, command=self.log.yview, width=10, bg=LG, troughcolor=LG,
            activebackground=BDR, relief="flat", bd=0, highlightthickness=0,
        )
        self.log.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)

        self.log.tag_configure("ts", foreground=GRY2)
        self.log.tag_configure("INFO", foreground=BLU)
        self.log.tag_configure("SUCESSO", foreground=GRN)
        self.log.tag_configure("AVISO", foreground=ORG)
        self.log.tag_configure("ERRO", foreground=ERR)
        self.log.tag_configure("msg_INFO", foreground="#d0d0dc")
        self.log.tag_configure("msg_SUCESSO", foreground="#dcfce7")
        self.log.tag_configure("msg_AVISO", foreground="#fef3c7")
        self.log.tag_configure("msg_ERRO", foreground="#fee2e2")

    def _metric_card(self, parent, label: str, val: str, sub: str, color: str,
                     first=False, last=False) -> tuple[tk.Label, tk.Label]:
        padx = (0, 5) if first else (5, 0) if last else 5
        card = RCard(parent, bg=CD, radius=12, pad=12, width=10, height=84, parent_bg=MN)
        card.pack(side="left", fill="both", expand=True, padx=padx)
        b = card.body

        tk.Frame(b, bg=color, height=3, width=24).pack(anchor="w")
        tk.Label(b, text=label.upper(), bg=CD, fg=GRY,
                 font=(FONT, 8, "bold"), anchor="w").pack(anchor="w", pady=(6, 0))
        lbl = tk.Label(b, text=val, bg=CD, fg=color,
                       font=(FONT, 19, "bold"), anchor="w")
        lbl.pack(anchor="w")
        sub_lbl = tk.Label(b, text=sub, bg=CD, fg=GRY2,
                           font=(FONT, 8), anchor="w")
        sub_lbl.pack(anchor="w")
        return lbl, sub_lbl

    # ─────────────────────────── ABA RESULTADOS ───────────────────────────────
    def _build_resultados(self):
        f = tk.Frame(self._content, bg=MN)
        self._resultados = f

        # ── Barra de filtros ──
        flt_card = RCard(f, bg=CD, radius=12, pad=12, height=106, parent_bg=MN)
        flt_card.pack(fill="x", padx=16, pady=(14, 10))
        fb = flt_card.body

        self._flt_busca = tk.StringVar()
        self._flt_classif = tk.StringVar(value="Todas")
        self._flt_status = tk.StringVar(value="Todos")
        self._flt_ordem = tk.StringVar(value="Mais vantajosos (S→C)")
        self._flt_margem = tk.StringVar()
        self._flt_taxa = tk.StringVar()
        self._flt_prazo = tk.StringVar()
        self._flt_lib = tk.StringVar()

        r1 = tk.Frame(fb, bg=CD)
        r1.pack(fill="x", pady=(0, 8))

        self._f_entry(r1, "Buscar (Nome / CPF)", self._flt_busca, width=24)
        self._f_combo(r1, "Classificação", self._flt_classif,
                      ["Todas", "S", "A", "B", "C", "S e A", "Pendente"], width=12)
        self._f_combo(r1, "Status", self._flt_status, [
            "Todos", "Com oportunidade", "Oportunidade 120x", "Oportunidade 144x",
            "Sem oportunidade", "Sem contratos", "Margem insuficiente", "Pendente",
            "Erro", "Aguardando",
        ], width=19)
        self._f_combo(r1, "Ordenar por", self._flt_ordem, [
            "Mais vantajosos (S→C)", "Liberação 120x", "Liberação 144x",
            "Maior taxa", "Prazo restante", "Margem", "Nome (A-Z)",
        ], width=21)

        r2 = tk.Frame(fb, bg=CD)
        r2.pack(fill="x")

        self._f_entry(r2, "Margem mín (R$)", self._flt_margem, width=11)
        self._f_entry(r2, "Taxa mín (%)", self._flt_taxa, width=9)
        self._f_entry(r2, "Prazo rest. mín", self._flt_prazo, width=10)
        self._f_entry(r2, "Liberação mín (R$)", self._flt_lib, width=12)

        btns = tk.Frame(r2, bg=CD)
        btns.pack(side="right", pady=(10, 0))
        for text, cmd, bg, hov in [
            ("Limpar", self._limpar_filtros, CD2, BDR),
            ("Atualizar", self._recarregar_dados_gui, CD2, BDR),
            ("Exportar filtrados", self._exportar_filtrados, R, R_HI),
            ("Abrir pasta", lambda: _open_path(_pasta_bot()), CD2, BDR),
        ]:
            b = RButton(btns, text=text, command=cmd, bg=bg, hover=hov, fg=WHT,
                        height=28, radius=7, font=(FONT, 8, "bold"), parent_bg=CD)
            b.configure(width=118 if "Exportar" in text else 84)
            b.pack(side="left", padx=(6, 0))

        for var in (self._flt_busca, self._flt_margem, self._flt_taxa,
                    self._flt_prazo, self._flt_lib):
            var.trace_add("write", lambda *_a: self._aplicar_filtros_tabela())
        for var in (self._flt_classif, self._flt_status, self._flt_ordem):
            var.trace_add("write", lambda *_a: self._on_ordem_combo())

        # ── Tabela limpa (8 colunas) ──
        tbl_card = RCard(f, bg=CD, radius=12, pad=10, parent_bg=MN)
        tbl_card.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        tb = tbl_card.body

        cols = ("nome", "contratos", "margem", "parcelas", "lib120", "lib144", "classif", "status")
        self._tree = ttk.Treeview(
            tb, columns=cols, show="headings",
            style="Arqueiro.Treeview", selectmode="browse",
        )

        col_cfg = [
            ("nome", "Nome do cliente", 240, "w", "Nome (A-Z)"),
            ("contratos", "Contratos", 76, "center", "Contratos"),
            ("margem", "Margem", 104, "e", "Margem"),
            ("parcelas", "Total parcelas", 108, "e", "Total parcelas"),
            ("lib120", "Liberação 120x", 122, "e", "Liberação 120x"),
            ("lib144", "Liberação 144x", 122, "e", "Liberação 144x"),
            ("classif", "Classificação", 96, "center", "Mais vantajosos (S→C)"),
            ("status", "Status", 148, "w", "Status"),
        ]
        for cid, heading, width, anchor, sort_key in col_cfg:
            self._tree.heading(
                cid, text=heading,
                command=lambda sk=sort_key: self._ordenar_por_coluna(sk),
            )
            self._tree.column(cid, width=width, minwidth=68, anchor=anchor)

        vsb = tk.Scrollbar(tb, command=self._tree.yview, width=10, bg=CD,
                           troughcolor=CD, activebackground=BDR, relief="flat", bd=0)
        self._tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self._tree.pack(fill="both", expand=True)

        self._tree.tag_configure("cl_S", foreground=GRN)
        self._tree.tag_configure("cl_A", foreground=TEAL)
        self._tree.tag_configure("cl_B", foreground=ORG)
        self._tree.tag_configure("cl_C", foreground=GRY)
        self._tree.tag_configure("cl_Pendente", foreground=BLU)
        self._tree.tag_configure("st_Erro", foreground=ERR)
        self._tree.tag_configure("st_Margem", foreground=ORG)
        self._tree.tag_configure("st_Normal", foreground=GRY)

        self._tree.bind("<Double-1>", lambda _e: self._abrir_detalhes_selecionado())
        self._tree.bind("<Return>", lambda _e: self._abrir_detalhes_selecionado())

        # ── Rodapé de contagem + ação de detalhes ──
        foot = tk.Frame(f, bg=MN)
        foot.pack(fill="x", padx=16, pady=(0, 12))
        self.lbl_res_info = tk.Label(
            foot, text="Exibindo 0 de 0 clientes", bg=MN, fg=GRY, font=(FONT, 9),
        )
        self.lbl_res_info.pack(side="left")

        det_btn = RButton(
            foot, text="Ver detalhes do cliente", command=self._abrir_detalhes_selecionado,
            bg=CD, hover=CD2, fg=WHT, height=30, radius=8,
            font=(FONT, 9, "bold"), parent_bg=MN,
        )
        det_btn.configure(width=180)
        det_btn.pack(side="right")

    def _f_entry(self, parent, label: str, var: tk.StringVar, width: int = 14):
        box = tk.Frame(parent, bg=CD)
        box.pack(side="left", padx=(0, 10))
        tk.Label(box, text=label, bg=CD, fg=GRY2, font=(FONT, 8), anchor="w").pack(anchor="w")
        tk.Entry(
            box, textvariable=var, width=width, font=(FONT, 9),
            bg=IP, fg=WHT, insertbackground=R, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BDR, highlightcolor=R,
        ).pack(ipady=4)

    def _f_combo(self, parent, label: str, var: tk.StringVar, values: list[str], width: int = 14):
        box = tk.Frame(parent, bg=CD)
        box.pack(side="left", padx=(0, 10))
        tk.Label(box, text=label, bg=CD, fg=GRY2, font=(FONT, 8), anchor="w").pack(anchor="w")
        cb = ttk.Combobox(
            box, textvariable=var, values=values, state="readonly",
            width=width, style="Arqueiro.TCombobox", font=(FONT, 9),
        )
        cb.pack()

    def _on_ordem_combo(self):
        self._ord_col_atual = self._flt_ordem.get()
        self._ord_col_reverso = False
        self._aplicar_filtros_tabela()

    def _ordenar_por_coluna(self, sort_key: str):
        if self._ord_col_atual == sort_key:
            self._ord_col_reverso = not self._ord_col_reverso
        else:
            self._ord_col_atual = sort_key
            self._ord_col_reverso = False
        if sort_key in (
            "Mais vantajosos (S→C)", "Liberação 120x", "Liberação 144x",
            "Maior taxa", "Prazo restante", "Margem", "Nome (A-Z)",
        ):
            self._flt_ordem.set(sort_key)
        self._aplicar_filtros_tabela()

    def _limpar_filtros(self):
        self._flt_busca.set("")
        self._flt_classif.set("Todas")
        self._flt_status.set("Todos")
        self._flt_margem.set("")
        self._flt_taxa.set("")
        self._flt_prazo.set("")
        self._flt_lib.set("")
        self._ord_col_atual = "Mais vantajosos (S→C)"
        self._ord_col_reverso = False
        self._flt_ordem.set("Mais vantajosos (S→C)")
        self._aplicar_filtros_tabela()

    def _aplicar_filtros_tabela(self):
        if not hasattr(self, "_tree"):
            return
        visiveis = filtrar_e_ordenar_analises(
            self._analises,
            busca=self._flt_busca.get(),
            classificacao=self._flt_classif.get(),
            status=self._flt_status.get(),
            margem_min=self._flt_margem.get(),
            taxa_min=self._flt_taxa.get(),
            prazo_rest_min=self._flt_prazo.get(),
            liberacao_min=self._flt_lib.get(),
            ordenar_por=self._ord_col_atual,
            reverso=self._ord_col_reverso,
        )
        self._analises_visiveis = visiveis

        self._tree.delete(*self._tree.get_children())
        cont_cl = {"S": 0, "A": 0, "B": 0, "C": 0, "Pendente": 0}
        for i, a in enumerate(visiveis):
            cl = a.get("classificacao", "—") or "—"
            st = a.get("status_operacional", "")
            if cl in cont_cl:
                cont_cl[cl] += 1

            if st == analise.STATUS_OP_ERRO:
                tag = "st_Erro"
            elif st == analise.STATUS_OP_MARGEM_INSUFICIENTE:
                tag = "st_Margem"
            elif cl in ("S", "A", "B", "C", "Pendente"):
                tag = f"cl_{cl}"
            else:
                tag = "st_Normal"

            vals = (
                a.get("nome", ""),
                str(a.get("qtd_contratos", 0)),
                analise.formatar_moeda_br(a.get("margem_dec")),
                analise.formatar_moeda_br(a.get("soma_parcelas_total")),
                analise.formatar_moeda_br(a.get("liberacao_120x")),
                analise.formatar_moeda_br(a.get("liberacao_144x")),
                cl,
                st,
            )
            self._tree.insert("", "end", iid=str(i), values=vals, tags=(tag,))

        self.lbl_res_info.config(
            text=(
                f"Exibindo {len(visiveis)} de {len(self._analises)} clientes  ·  "
                f"S: {cont_cl['S']}  ·  A: {cont_cl['A']}  ·  "
                f"B: {cont_cl['B']}  ·  C: {cont_cl['C']}  ·  Pend.: {cont_cl['Pendente']}"
            )
        )

    def _abrir_detalhes_selecionado(self):
        sel = self._tree.selection()
        if not sel:
            messagebox.showinfo("Detalhes", "Selecione um cliente na tabela para abrir os detalhes.", parent=self.root)
            return
        try:
            idx = int(sel[0])
            cliente = self._analises_visiveis[idx]
        except Exception:
            return
        self._mostrar_modal_cliente(cliente)

    def _mostrar_modal_cliente(self, cliente: dict):
        win = tk.Toplevel(self.root)
        win.title(f"Detalhes — {cliente.get('nome', '')}")
        win.configure(bg=MN)
        win.geometry("920x620")
        win.minsize(780, 500)
        win.transient(self.root)

        # Cabeçalho
        hdr = RCard(win, bg=CD, radius=12, pad=14, height=112, parent_bg=MN)
        hdr.pack(fill="x", padx=16, pady=(14, 10))
        hb = hdr.body

        top = tk.Frame(hb, bg=CD)
        top.pack(fill="x")
        tk.Label(top, text=cliente.get("nome", ""), bg=CD, fg=WHT,
                 font=(FONT, 13, "bold")).pack(side="left")

        cl = cliente.get("classificacao", "—")
        cl_cor = {"S": GRN, "A": TEAL, "B": ORG, "C": GRY, "Pendente": BLU}.get(cl, GRY)
        tk.Label(
            top, text=f"  Classe {cl}  ·  Score {cliente.get('score_vantagem', 0):.1f}  ",
            bg=CD2, fg=cl_cor, font=(FONT, 9, "bold"), padx=8, pady=3,
        ).pack(side="right")

        sub = tk.Frame(hb, bg=CD)
        sub.pack(fill="x", pady=(4, 4))
        tel = cliente.get("telefone") or f"({cliente.get('ddd', '')}) {cliente.get('celular', '')}".strip()
        tk.Label(
            sub,
            text=(
                f"CPF: {cliente.get('cpf', '—')}   ·   Telefone: {tel or '—'}   ·   "
                f"Margem: {analise.formatar_moeda_br(cliente.get('margem_dec'))}   ·   "
                f"Status: {cliente.get('status_operacional', '')}"
            ),
            bg=CD, fg=GRY, font=(FONT, 9), anchor="w",
        ).pack(anchor="w")

        tk.Label(
            hb, text=cliente.get("resumo_classificacao", ""),
            bg=CD, fg=WHT, font=(FONT, 9), anchor="w", wraplength=840, justify="left",
        ).pack(anchor="w")

        alertas = cliente.get("alertas") or []
        if alertas:
            textos_alerta = " · ".join(analise.ALERTAS_LABELS.get(a, a) for a in alertas)
            tk.Label(
                hb, text=f"Sinalizações: {textos_alerta}",
                bg=CD, fg=ORG, font=(FONT, 8), anchor="w", wraplength=840, justify="left",
            ).pack(anchor="w", pady=(3, 0))

        # Comparativo 120x vs 144x
        comp_row = tk.Frame(win, bg=MN)
        comp_row.pack(fill="x", padx=16, pady=(0, 10))
        comp = cliente.get("comparacao") or {}
        sims = comp.get("simulacoes", {})
        for idx_p, prazo in enumerate(("120", "144")):
            s = sims.get(prazo, {})
            card = RCard(comp_row, bg=CD, radius=12, pad=12, height=136, parent_bg=MN)
            card.pack(side="left", fill="both", expand=True, padx=(0, 6) if idx_p == 0 else (6, 0))
            b = card.body
            tk.Label(b, text=f"SIMULAÇÃO {prazo}x (coef. {s.get('coeficiente', '—')})",
                     bg=CD, fg=R if str(cliente.get("prazo_recomendado")) == prazo else WHT,
                     font=(FONT, 9, "bold"), anchor="w").pack(anchor="w")
            linhas = [
                f"Situação: {s.get('situacao') or '—'}   ·   Elegibilidade: {s.get('elegibilidade') or '—'}",
                f"Soma parcelas: {analise.formatar_moeda_br(s.get('soma_parcelas'))}   ·   Ajuste margem: {analise.formatar_moeda_br(s.get('ajuste_margem'))}",
                f"Parcela disponível: {analise.formatar_moeda_br(s.get('parcela_disponivel'))}   ·   Saldo devedor: {analise.formatar_moeda_br(s.get('soma_saldos'))}",
                f"Liberação: {analise.formatar_moeda_br(s.get('liberacao'))}   ·   Líquido cliente: {analise.formatar_moeda_br(s.get('cliente'))}",
                f"Empresa: {analise.formatar_moeda_br(s.get('empresa'))}   ·   Comissão: {analise.formatar_moeda_br(s.get('comissao'))}   ·   Regra: {s.get('regra') or '—'}",
            ]
            for lin in linhas:
                tk.Label(b, text=lin, bg=CD, fg=GRY, font=(FONT_MONO, 8), anchor="w").pack(anchor="w", pady=1)

        # Tabela individual de contratos
        ct_card = RCard(win, bg=CD, radius=12, pad=10, parent_bg=MN)
        ct_card.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        cb = ct_card.body
        tk.Label(cb, text="CONTRATOS INDIVIDUAIS", bg=CD, fg=GRY2,
                 font=(FONT, 8, "bold"), anchor="w").pack(anchor="w", pady=(0, 6))

        ct_cols = ("contrato", "taxa", "prazo", "pagas", "restantes", "parcela", "saldo", "lib120", "lib144", "alertas")
        tree_ct = ttk.Treeview(cb, columns=ct_cols, show="headings", style="Arqueiro.Treeview")
        for cid, title, w, anch in [
            ("contrato", "Contrato", 95, "w"),
            ("taxa", "Taxa", 78, "center"),
            ("prazo", "Prazo", 56, "center"),
            ("pagas", "Pagas", 56, "center"),
            ("restantes", "Restantes", 68, "center"),
            ("parcela", "Parcela", 92, "e"),
            ("saldo", "Saldo devedor", 104, "e"),
            ("lib120", "Lib. 120x", 92, "e"),
            ("lib144", "Lib. 144x", 92, "e"),
            ("alertas", "Sinalizações", 160, "w"),
        ]:
            tree_ct.heading(cid, text=title)
            tree_ct.column(cid, width=w, minwidth=48, anchor=anch)

        for c in cliente.get("contratos", []):
            l120 = analise.formatar_moeda_br(c.get("liberacao_120x"))
            if c.get("incluido_120x") is False:
                l120 += " (excl.)"
            l144 = analise.formatar_moeda_br(c.get("liberacao_144x"))
            if c.get("incluido_144x") is False:
                l144 += " (excl.)"
            tree_ct.insert("", "end", values=(
                c.get("contrato", ""),
                c.get("taxa") or "—",
                c.get("parcelas") or "—",
                c.get("parcelas_pagas") or "—",
                str(c["parcelas_restantes"]) if c.get("parcelas_restantes") is not None else "—",
                analise.formatar_moeda_br(c.get("parcela_dec")),
                analise.formatar_moeda_br(c.get("saldo_dec")),
                l120,
                l144,
                ", ".join(c.get("alertas") or []) or "Normal",
            ))
        tree_ct.pack(fill="both", expand=True)

    def _exportar_filtrados(self):
        if not self._analises_visiveis:
            messagebox.showinfo("Exportar", "Nenhum registro filtrado para exportar.", parent=self.root)
            return
        caminho = filedialog.asksaveasfilename(
            parent=self.root,
            title="Exportar resultados filtrados",
            defaultextension=".xlsx",
            filetypes=[("Planilha Excel", "*.xlsx"), ("CSV (ponto e vírgula)", "*.csv")],
            initialdir=_pasta_bot(),
            initialfile="resultados_filtrados_selecao.xlsx",
        )
        if not caminho:
            return
        cpfs = [a.get("cpf", "") for a in self._analises_visiveis]
        nomes = [a.get("nome", "") for a in self._analises_visiveis]
        pares = set(zip(nomes, cpfs))
        if not self._df_atual.empty and "CPF" in self._df_atual.columns:
            mask = [
                (str(r.get("Nome", "")).strip() or "Lead", str(r.get("CPF", "")).strip()) in pares
                for _, r in self._df_atual.fillna("").iterrows()
            ]
            df_exp = self._df_atual.loc[mask].copy()
        else:
            df_exp = pd.DataFrame(self._analises_visiveis)
        try:
            bot._exportar_atomico(df_exp, caminho)
            self._ilog(f"Exportação filtrada salva em {os.path.basename(caminho)} ({len(df_exp)} linhas).", nivel="SUCESSO")
            messagebox.showinfo("Exportado", f"Arquivo salvo com sucesso:\n{caminho}", parent=self.root)
        except Exception as exc:
            messagebox.showerror("Erro ao exportar", str(exc), parent=self.root)

    # ─────────────────────────── CONFIGURAÇÕES ───────────────────────────────
    def _build_config(self):
        f = tk.Frame(self._content, bg=MN)
        self._config_tab = f

        cv = tk.Canvas(f, bg=MN, bd=0, highlightthickness=0)
        vsb = tk.Scrollbar(
            f, command=cv.yview, width=10, bg=MN, troughcolor=MN,
            activebackground=BDR, relief="flat", bd=0, highlightthickness=0,
        )
        cv.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)

        inner = tk.Frame(cv, bg=MN)
        win = cv.create_window(0, 0, anchor="nw", window=inner)
        cv.bind("<Configure>", lambda ev: cv.itemconfigure(win, width=ev.width))
        inner.bind("<Configure>", lambda _ev: cv.configure(scrollregion=cv.bbox("all")))

        def _roda(ev):
            cv.yview_scroll(int(-ev.delta / 120), "units")

        cv.bind("<Enter>", lambda _ev: cv.bind_all("<MouseWheel>", _roda))
        cv.bind("<Leave>", lambda _ev: cv.unbind_all("<MouseWheel>"))

        self._cfg_acesso(inner)
        self._cfg_navegador(inner)
        self._cfg_gmail(inner)

        self._cfg_carregar_navegador()
        self._cfg_atualizar_acesso()
        self._cfg_atualizar_gmail()

    def _cfg_titulo(self, p, texto: str, sub: str = ""):
        tk.Label(p, text=texto, bg=CD, fg=WHT, font=(FONT, 11, "bold"), anchor="w").pack(fill="x")
        if sub:
            tk.Label(p, text=sub, bg=CD, fg=GRY, font=(FONT, 9),
                     anchor="w", justify="left").pack(fill="x", pady=(2, 0))

    def _cfg_entry(self, p, var: tk.StringVar, show: str = "") -> tk.Entry:
        return tk.Entry(
            p, textvariable=var, font=(FONT, 10), bg=IP, fg=WHT,
            insertbackground=R, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BDR, highlightcolor=R, show=show,
        )

    def _cfg_campo(self, p, rotulo: str, var: tk.StringVar, show: str = ""):
        tk.Label(p, text=rotulo, bg=CD, fg=GRY, font=(FONT, 9), anchor="w").pack(fill="x", pady=(8, 2))
        e = self._cfg_entry(p, var, show)
        e.pack(fill="x", ipady=5)
        return e

    def _cfg_campo_caminho(self, p, rotulo: str, var: tk.StringVar, procurar):
        tk.Label(p, text=rotulo, bg=CD, fg=GRY, font=(FONT, 9), anchor="w").pack(fill="x", pady=(8, 2))
        row = tk.Frame(p, bg=CD)
        row.pack(fill="x")
        b = RButton(row, text="Procurar…", command=procurar, bg=CD2, hover=BDR,
                    fg=WHT, height=30, radius=8, font=(FONT, 9), parent_bg=CD)
        b.configure(width=96)
        b.pack(side="right", padx=(8, 0))
        self._cfg_entry(row, var).pack(side="left", fill="x", expand=True, ipady=5)

    def _cfg_acesso(self, p):
        self._cfg_cpf_var = tk.StringVar()
        self._cfg_senha_var = tk.StringVar()

        card = RCard(p, bg=CD, radius=12, pad=16, height=286, parent_bg=MN)
        card.pack(fill="x", padx=16, pady=(16, 0))
        b = card.body

        self._cfg_titulo(b, "Acesso ao portal (Santander)")

        lin = tk.Frame(b, bg=CD)
        lin.pack(fill="x", pady=(6, 0))
        self._cfg_lbl_cpf = tk.Label(lin, text="CPF definido: —", bg=CD, fg=GRY, font=(FONT, 9))
        self._cfg_lbl_cpf.pack(side="left")
        self._cfg_lbl_senha = tk.Label(lin, text="Senha definida: —", bg=CD, fg=GRY, font=(FONT, 9))
        self._cfg_lbl_senha.pack(side="left", padx=(18, 0))

        self._cfg_campo(b, "CPF", self._cfg_cpf_var)
        self._cfg_campo(b, "Senha", self._cfg_senha_var, show="•")

        RButton(b, text="Salvar acesso", command=self._cfg_salvar_acesso,
                bg=R, hover=R_HI, fg=WHT, height=34, radius=9,
                font=(FONT, 10, "bold"), parent_bg=CD).pack(fill="x", pady=(12, 0))

        tk.Label(b, text="Deixe a senha em branco para manter a que já está salva.",
                 bg=CD, fg=GRY2, font=(FONT, 8), anchor="w").pack(fill="x", pady=(6, 0))

    def _cfg_ler_acesso(self) -> tuple[bool, bool]:
        cfg = configparser.ConfigParser(interpolation=None)
        try:
            cfg.read(_arq_bot("credenciais.ini"), encoding="utf-8")
            cpf = cfg.get("acesso", "cpf", fallback="").strip()
            senha = cfg.get("acesso", "senha", fallback="").strip()
        except Exception:
            return False, False
        return bool(cpf), bool(senha)

    def _cfg_atualizar_acesso(self):
        tem_cpf, tem_senha = self._cfg_ler_acesso()
        self._cfg_lbl_cpf.config(text=f"CPF definido: {'sim' if tem_cpf else 'não'}", fg=GRN if tem_cpf else GRY)
        self._cfg_lbl_senha.config(text=f"Senha definida: {'sim' if tem_senha else 'não'}", fg=GRN if tem_senha else GRY)

    def _cfg_salvar_acesso(self):
        cpf = self._cfg_cpf_var.get().strip()
        senha = self._cfg_senha_var.get().strip()
        if not (cpf or senha):
            self._ilog("Preencha CPF ou senha antes de salvar.", nivel="AVISO")
            return
        caminho = _arq_bot("credenciais.ini")
        cfg = configparser.ConfigParser(interpolation=None)
        try:
            cfg.read(caminho, encoding="utf-8")
        except Exception:
            pass
        if not cfg.has_section("acesso"):
            cfg.add_section("acesso")
        if cpf:
            cfg.set("acesso", "cpf", cpf)
        if senha:
            cfg.set("acesso", "senha", senha)
        try:
            with open(caminho, "w", encoding="utf-8") as fh:
                cfg.write(fh)
        except OSError as e:
            self._ilog(f"Não deu para salvar o acesso: {e}", nivel="ERRO")
            return
        getattr(bot, "recarregar_credenciais", lambda: None)()
        self._cfg_cpf_var.set("")
        self._cfg_senha_var.set("")
        self._cfg_atualizar_acesso()
        self._ilog("Credenciais de acesso salvas.", nivel="SUCESSO")

    def _cfg_navegador(self, p):
        self._cfg_exe_var = tk.StringVar()
        self._cfg_perfil_var = tk.StringVar()

        card = RCard(p, bg=CD, radius=12, pad=16, height=276, parent_bg=MN)
        card.pack(fill="x", padx=16, pady=(14, 0))
        b = card.body

        self._cfg_titulo(
            b, "Navegador",
            "Feche o navegador antes de iniciar o bot — o perfil fica travado por um processo só.",
        )
        self._cfg_campo_caminho(b, "Executável do navegador", self._cfg_exe_var, self._cfg_procurar_exe)
        self._cfg_campo_caminho(b, "Pasta de perfil", self._cfg_perfil_var, self._cfg_procurar_perfil)

        row = tk.Frame(b, bg=CD)
        row.pack(fill="x", pady=(14, 0))
        bd = RButton(row, text="Detectar", command=self._cfg_detectar,
                     bg=CD2, hover=BDR, fg=WHT, height=34, radius=9,
                     font=(FONT, 10, "bold"), parent_bg=CD)
        bd.configure(width=130)
        bd.pack(side="left", padx=(0, 8))
        RButton(row, text="Salvar navegador", command=self._cfg_salvar_navegador,
                bg=R, hover=R_HI, fg=WHT, height=34, radius=9,
                font=(FONT, 10, "bold"), parent_bg=CD).pack(side="left", fill="x", expand=True)

    def _cfg_procurar_exe(self):
        atual = self._cfg_exe_var.get().strip()
        ini = os.path.dirname(atual) if atual else os.environ.get("ProgramFiles", "")
        caminho = filedialog.askopenfilename(
            parent=self.root, title="Executável do navegador",
            initialdir=ini or None, filetypes=[("Programa", "*.exe"), ("Todos", "*.*")],
        )
        if caminho:
            self._cfg_exe_var.set(os.path.normpath(caminho))

    def _cfg_procurar_perfil(self):
        atual = self._cfg_perfil_var.get().strip()
        caminho = filedialog.askdirectory(
            parent=self.root, title="Pasta de perfil do navegador",
            initialdir=atual or os.environ.get("LOCALAPPDATA", "") or None,
        )
        if caminho:
            self._cfg_perfil_var.set(os.path.normpath(caminho))

    def _cfg_detectar(self):
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        la = os.environ.get("LOCALAPPDATA", "")

        brave = os.path.join(la, r"BraveSoftware\Brave-Browser\User Data")
        chrome = os.path.join(la, r"Google\Chrome\User Data")
        edge = os.path.join(la, r"Microsoft\Edge\User Data")

        candidatos = [
            (os.path.join(pf, r"BraveSoftware\Brave-Browser\Application\brave.exe"), brave),
            (os.path.join(pf86, r"BraveSoftware\Brave-Browser\Application\brave.exe"), brave),
            (os.path.join(la, r"BraveSoftware\Brave-Browser\Application\brave.exe"), brave),
            (os.path.join(pf, r"Google\Chrome\Application\chrome.exe"), chrome),
            (os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"), chrome),
            (os.path.join(la, r"Google\Chrome\Application\chrome.exe"), chrome),
            (os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"), edge),
        ]
        for exe, perfil in candidatos:
            if os.path.exists(exe):
                self._cfg_exe_var.set(os.path.normpath(exe))
                self._cfg_perfil_var.set(os.path.normpath(perfil))
                self._ilog(f"Navegador encontrado: {os.path.basename(exe)}", nivel="SUCESSO")
                return
        self._ilog("Nenhum navegador encontrado nos caminhos usuais.", nivel="AVISO")

    def _cfg_carregar_navegador(self):
        cfg = configparser.ConfigParser(interpolation=None)
        try:
            cfg.read(_arq_bot("config.ini"), encoding="utf-8")
            self._cfg_exe_var.set(cfg.get("navegador", "executavel", fallback="").strip())
            self._cfg_perfil_var.set(cfg.get("navegador", "perfil", fallback="").strip())
        except Exception:
            pass

    def _cfg_salvar_navegador(self):
        exe = self._cfg_exe_var.get().strip()
        perfil = self._cfg_perfil_var.get().strip()
        caminho = _arq_bot("config.ini")
        cfg = configparser.ConfigParser(interpolation=None)
        try:
            cfg.read(caminho, encoding="utf-8")
        except Exception:
            pass
        if not cfg.has_section("navegador"):
            cfg.add_section("navegador")
        cfg.set("navegador", "executavel", exe)
        cfg.set("navegador", "perfil", perfil)
        try:
            with open(caminho, "w", encoding="utf-8") as fh:
                cfg.write(fh)
        except OSError as e:
            self._ilog(f"Não deu para salvar o navegador: {e}", nivel="ERRO")
            return
        getattr(bot, "recarregar_config", lambda: None)()
        self._ilog("Configuração do navegador salva.", nivel="SUCESSO")

    def _cfg_gmail(self, p):
        card = RCard(p, bg=CD, radius=12, pad=16, height=256, parent_bg=MN)
        card.pack(fill="x", padx=16, pady=(14, 16))
        b = card.body

        self._cfg_titulo(
            b, "Código automático pelo Gmail",
            "Opcional. Sem isso o código de 6 dígitos é digitado à mão na barra ao lado, a cada login.",
        )
        self._cfg_lbl_cred = tk.Label(b, text="credentials.json: —", bg=CD, fg=GRY, font=(FONT, 9), anchor="w")
        self._cfg_lbl_cred.pack(fill="x", pady=(10, 0))
        self._cfg_lbl_token = tk.Label(b, text="token_gmail.json: —", bg=CD, fg=GRY, font=(FONT, 9), anchor="w")
        self._cfg_lbl_token.pack(fill="x", pady=(2, 0))

        row = tk.Frame(b, bg=CD)
        row.pack(fill="x", pady=(14, 0))
        bc = RButton(row, text="Selecionar credentials.json…", command=self._cfg_selecionar_credentials,
                     bg=CD2, hover=BDR, fg=WHT, height=34, radius=9, font=(FONT, 10, "bold"), parent_bg=CD)
        bc.configure(width=232)
        bc.pack(side="left", padx=(0, 8))
        self._btn_gmail = RButton(row, text="Autorizar Gmail", command=self._cfg_autorizar_gmail,
                                  bg=R, hover=R_HI, fg=WHT, height=34, radius=9, font=(FONT, 10, "bold"), parent_bg=CD)
        self._btn_gmail.pack(side="left", fill="x", expand=True)

        RButton(b, text="Abrir tutorial", command=self._cfg_abrir_tutorial,
                bg=CD2, hover=BDR, fg=GRY, height=30, radius=8, font=(FONT, 9), parent_bg=CD).pack(fill="x", pady=(8, 0))

    def _cfg_atualizar_gmail(self):
        tem_cred = os.path.exists(_arq_bot("credentials.json"))
        tem_token = os.path.exists(_arq_bot("token_gmail.json"))
        self._cfg_lbl_cred.config(text=f"credentials.json: {'encontrado' if tem_cred else 'não encontrado'}", fg=GRN if tem_cred else GRY)
        self._cfg_lbl_token.config(text=f"token_gmail.json: {'autorizado' if tem_token else 'não autorizado'}", fg=GRN if tem_token else GRY)

    def _cfg_selecionar_credentials(self):
        origem = filedialog.askopenfilename(parent=self.root, title="Selecione o credentials.json",
                                            filetypes=[("JSON", "*.json"), ("Todos", "*.*")])
        if not origem:
            return
        destino = _arq_bot("credentials.json")
        try:
            if os.path.abspath(origem) != os.path.abspath(destino):
                shutil.copy2(origem, destino)
        except (OSError, shutil.Error) as e:
            self._ilog(f"Não deu para copiar credentials.json: {e}", nivel="ERRO")
            return
        self._cfg_atualizar_gmail()
        self._ilog("credentials.json salvo na pasta do bot.", nivel="SUCESSO")

    def _cfg_autorizar_gmail(self):
        if self._gmail_ocupado:
            return
        if not os.path.exists(_arq_bot("credentials.json")):
            self._ilog("Selecione credentials.json antes de autorizar.", nivel="AVISO")
            return
        self._gmail_ocupado = True
        self._btn_gmail.set(text="Abrindo navegador…", bg=CD2, hover=CD2, fg=GRY)

        def tarefa():
            erro = None
            try:
                import gmail_otp
                gmail_otp._get_service()
            except Exception as e:
                erro = str(e).strip() or e.__class__.__name__
            try:
                self.root.after(0, lambda: self._cfg_gmail_fim(erro))
            except Exception:
                self._gmail_ocupado = False

        self._gmail_thread = threading.Thread(target=tarefa, daemon=True)
        self._gmail_thread.start()

    def _cfg_gmail_fim(self, erro: str | None):
        self._gmail_ocupado = False
        self._btn_gmail.set(text="Autorizar Gmail", bg=R, hover=R_HI, fg=WHT)
        self._cfg_atualizar_gmail()
        if erro:
            self._ilog(f"Gmail não autorizado: {erro[:200]}", nivel="ERRO")
        else:
            self._ilog("Gmail autorizado.", nivel="SUCESSO")

    def _cfg_abrir_tutorial(self):
        caminho = _arq_bot("TUTORIAL-GMAIL.md")
        if not os.path.exists(caminho):
            self._ilog("TUTORIAL-GMAIL.md não está na pasta do bot.", nivel="AVISO")
            return
        _open_path(caminho)

    # ═══════════════════════════ CARGA E ESTADO INICIAL ═══════════════════════
    def _carregar_estado_inicial(self):
        try:
            df, metricas = bot.carregar_e_reconstruir_dados(salvar=False)
            estado = bot.carregar_estado_execucao()
        except FileNotFoundError:
            df = pd.DataFrame()
            metricas = analise.calcular_metricas_lote(df)
            estado = bot.carregar_estado_execucao()
        except Exception as exc:
            df = pd.DataFrame()
            metricas = analise.calcular_metricas_lote(df)
            estado = bot.carregar_estado_execucao()
            self._ilog(f"Erro ao carregar dados existentes: {exc}", nivel="AVISO")

        self._df_atual = df
        self._analises = analise.analisar_dataframe(df)
        self._aplicar_metricas(metricas)
        tele = bot._montar_telemetria(estado, metricas, metricas.get("aguardando", 0))
        self._aplicar_telemetria(tele)
        self._aplicar_filtros_tabela()

        if metricas["total"] > 0:
            self._ilog(
                f"Base carregada: {metricas['total']} clientes · {metricas['processados']} processados · "
                f"{metricas['com_oportunidade']} oportunidades · {metricas['aguardando']} aguardando.",
                nivel="INFO",
            )

    def _recarregar_dados_gui(self):
        self._carregar_estado_inicial()
        self._ilog("Dados e indicadores atualizados a partir dos arquivos salvos.", nivel="INFO")

    # ═══════════════════════════ AÇÕES DE EXECUÇÃO ════════════════════════════
    def _primary(self):
        if not self._running:
            self._do_start(modo="continuar")
        elif self._paused:
            self._do_resume()
        else:
            self._do_pause()

    def _do_start(self, *, modo: str = "continuar"):
        if hasattr(self, "guard") and self.guard:
            if not self.guard.is_authorized():
                from tkinter import simpledialog
                chave = simpledialog.askstring(
                    "Licença CoreGuard", "Insira a Chave de Ativação do ArqueiroBot:", parent=self.root
                )
                if chave:
                    try:
                        self.guard.activate(chave)
                        messagebox.showinfo("CoreGuard", "Licença ativada com sucesso!")
                    except Exception as exc:
                        messagebox.showerror("CoreGuard", f"Falha na ativação: {exc}")
                        return
                else:
                    messagebox.showwarning("CoreGuard", "Ativação necessária para iniciar o processamento.")
                    return

        if self._bot_thread and self._bot_thread.is_alive():
            return

        bot.python_stop_event.clear()
        bot._start_event.clear()
        getattr(bot, "_drenar_fila_otp", lambda: bot._otp_queue.queue.clear())()
        if hasattr(bot, "_pause_event"):
            bot._pause_event.clear()

        self._modo_atual = modo
        self._bot_thread = threading.Thread(target=lambda: bot.main_gui(modo=modo), daemon=True)
        self._bot_thread.start()
        self._running = True
        self._paused = False
        self._tick_ativo_inicio = time.monotonic()
        self._upd_btns()
        self._set_status("Iniciando...", True)
        self._etapa_atual = "Inicializando navegador e sessão"
        self.lbl_cur.config(text=f"Cliente atual: carregando lote ({modo})  ·  Etapa: {self._etapa_atual}")
        self._ilog(
            "Iniciando reprocessamento exclusivo de pendentes/erros."
            if modo == "reprocessar_falhas"
            else "Bot iniciado.",
            nivel="INFO",
        )

    def _do_pause(self):
        if hasattr(bot, "_pause_event"):
            bot._pause_event.set()
        if self._tick_ativo_inicio is not None:
            self._tempo_decorrido_base += time.monotonic() - self._tick_ativo_inicio
            self._tick_ativo_inicio = None
        self._paused = True
        self._upd_btns()
        self._set_status("Pausado", False)
        self._ilog("Bot pausado — concluirá o cliente atual antes de aguardar.", nivel="AVISO")

    def _do_resume(self):
        if hasattr(bot, "_pause_event"):
            bot._pause_event.clear()
        self._paused = False
        self._tick_ativo_inicio = time.monotonic()
        self._upd_btns()
        self._set_status("Rodando", True)
        self._ilog("Execução retomada.", nivel="INFO")

    def _stop(self):
        bot.python_stop_event.set()
        if hasattr(bot, "_pause_event"):
            bot._pause_event.clear()
        if self._tick_ativo_inicio is not None:
            self._tempo_decorrido_base += time.monotonic() - self._tick_ativo_inicio
            self._tick_ativo_inicio = None
        self._running = False
        self._paused = False
        self._upd_btns()
        self._set_status("Parando...", False)
        self._ilog("Sinal de parada enviado — encerrando com segurança.", nivel="AVISO")

    def _on_close(self):
        if self._running:
            bot.python_stop_event.set()
            if hasattr(bot, "_pause_event"):
                bot._pause_event.clear()
        self.root.destroy()

    def _upd_btns(self):
        if not self._running:
            self.btn_main.set(text="▶   Iniciar bot", bg=R, hover=R_HI)
            if hasattr(self, "btn_reproc"):
                self.btn_reproc.set_enabled(True)
        elif self._paused:
            self.btn_main.set(text="▶   Retomar", bg="#2e7d32", hover="#388e3c")
            if hasattr(self, "btn_reproc"):
                self.btn_reproc.set_enabled(False)
        else:
            self.btn_main.set(text="⏸   Pausar bot", bg="#d35400", hover="#e65100")
            if hasattr(self, "btn_reproc"):
                self.btn_reproc.set_enabled(False)

    # ═══════════════════════════ OTP ══════════════════════════════════════════
    def _send_otp(self):
        code = "".join(v.get() for v in self._otp_vars).strip()
        if not (code.isdigit() and len(code) == 6):
            self._ilog("Código OTP precisa ter 6 dígitos.", nivel="AVISO")
            self._otp_focar_vazio()
            return
        getattr(bot, "enfileirar_codigo", bot._otp_queue.put)(code)
        self._otp_limpar()
        self._ilog(f"OTP enviado: {code[:2]}••••", nivel="INFO")

    def _otp_limpar(self):
        for v in self._otp_vars:
            v.set("")
        if self._otp_entries:
            self._otp_entries[0].focus()

    def _otp_focar_vazio(self):
        for e, v in zip(self._otp_entries, self._otp_vars):
            if not v.get().strip():
                e.focus()
                return
        if self._otp_entries:
            self._otp_entries[0].focus()

    def _otp_key(self, _ev, i: int):
        if self._otp_vars[i].get() and i < 5:
            self._otp_entries[i + 1].focus()

    def _otp_back(self, _ev, i: int):
        if not self._otp_vars[i].get() and i > 0:
            self._otp_entries[i - 1].focus()

    # ═══════════════════════════ STATUS / TIMERS ══════════════════════════════
    def _set_status(self, text: str, running: bool):
        self._status_txt.config(text=text, fg=WHT if running else (ORG if self._paused else GRY))
        if not running:
            self._dot.config(fg=ORG if self._paused else GRY2)

    def _tick_dot(self):
        if self._running and not self._paused:
            self._dot_on = not self._dot_on
            self._dot.config(fg=R if self._dot_on else R_DK)
        self.root.after(600, self._tick_dot)

    def _tick_clock(self):
        if self._running and not self._paused and self._tick_ativo_inicio is not None:
            decorrido = self._tempo_decorrido_base + (time.monotonic() - self._tick_ativo_inicio)
            if hasattr(self, "_tele_lbls") and "decorrido" in self._tele_lbls:
                self._tele_lbls["decorrido"].config(text=_fmt_duracao(decorrido))
        self.root.after(1000, self._tick_clock)

    # ═══════════════════════════ LOG COM NÍVEIS ═══════════════════════════════
    def _set_log_filtro(self, nivel: str):
        self._log_filtro = nivel
        for n, lbl in self._log_filter_lbls.items():
            ativo = n == nivel
            lbl.config(bg=CD2 if ativo else LG, fg=WHT if ativo else GRY)
        self._render_log_completo()

    def _render_log_completo(self):
        if not hasattr(self, "log"):
            return
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        for ts, nivel, msg in self._log_entries:
            if self._log_filtro == "TODOS" or self._log_filtro == nivel:
                self._append_log_widget(ts, nivel, msg)
        self.log.see("end")
        self.log.config(state="disabled")

    def _append_log_widget(self, ts: str, nivel: str, msg: str):
        self.log.insert("end", f"{ts}  ", "ts")
        self.log.insert("end", f"[{nivel:<7}] ", nivel)
        self.log.insert("end", f"{msg}\n", f"msg_{nivel}")

    def _ilog(self, msg: str, nivel: str = "INFO"):
        nivel_norm = nivel if nivel in ("INFO", "SUCESSO", "AVISO", "ERRO") else "INFO"
        ts = _now()
        self._log_entries.append((ts, nivel_norm, msg))
        if len(self._log_entries) > 2000:
            self._log_entries = self._log_entries[-2000:]
        if not hasattr(self, "log"):
            return
        if self._log_filtro in ("TODOS", nivel_norm):
            self.log.config(state="normal")
            self._append_log_widget(ts, nivel_norm, msg)
            self.log.see("end")
            self.log.config(state="disabled")

    def _clear_log(self):
        self._log_entries.clear()
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")

    # ═══════════════════════════ MÉTRICAS & FILA ══════════════════════════════
    def _aplicar_metricas(self, m: dict):
        if not m:
            return
        self._metricas = dict(m)
        self._total = int(m.get("total", 0))
        proc = int(m.get("processados", 0))
        ag = int(m.get("aguardando", 0))
        com_opp = int(m.get("com_oportunidade", 0))
        opp120 = int(m.get("oportunidade_120x", 0))
        opp144 = int(m.get("oportunidade_144x", 0))
        sem_opp = int(m.get("sem_oportunidade", 0))
        sem_ct = int(m.get("sem_contratos", 0))
        margem_insuf = int(m.get("margem_insuficiente", 0))
        pend = int(m.get("pendentes", 0))
        erros = int(m.get("erros", 0))
        validos = int(m.get("validos", 0))
        taxa_tec = m.get("taxa_sucesso_tecnico")
        taxa_apr = m.get("taxa_aproveitamento")

        if hasattr(self, "_m"):
            mapa_sb = {
                "Total": str(self._total),
                "Processados": str(proc),
                "Aguardando": str(ag),
                "Com oportunidade": str(com_opp),
                "Pendentes": str(pend),
                "Erros": str(erros),
            }
            for k, v in mapa_sb.items():
                if k in self._m:
                    self._m[k].config(text=v)

        if hasattr(self, "_cards"):
            pct_lote = (proc / self._total * 100.0) if self._total > 0 else 0.0
            updates = {
                "total": (str(self._total), f"{com_opp} clientes c/ oportun."),
                "processados": (str(proc), f"{pct_lote:.1f}% do lote".replace(".", ",")),
                "aguardando": (str(ag), "na fila de consulta"),
                "sucesso_tecnico": (_fmt_pct(taxa_tec), f"{validos} / {proc} válidos"),
                "aproveitamento": (_fmt_pct(taxa_apr), f"{com_opp} oportun. / {validos} válidos"),
                "opp_120x": (str(opp120), "coef. 0,01800"),
                "opp_144x": (str(opp144), "coef. 0,01650"),
                "sem_oportunidade": (str(sem_opp), "sem liberação"),
                "sem_contratos": (str(sem_ct), "sem refinanciável"),
                "margem_insuf": (str(margem_insuf), "limite -R$ 50,00"),
                "erros_pend": (str(erros + pend), f"Erros: {erros} · Pend.: {pend}"),
            }
            for key, (val_txt, sub_txt) in updates.items():
                if key in self._cards:
                    val_lbl, sub_lbl = self._cards[key]
                    val_lbl.config(text=val_txt)
                    sub_lbl.config(text=sub_txt)

        if hasattr(self, "_pb") and hasattr(self, "lbl_pct"):
            self._pb_set(proc, self._total)

    def _aplicar_telemetria(self, tele: dict):
        if not tele:
            return
        self._telemetria = dict(tele)
        dec = tele.get("tempo_decorrido_s")
        if dec is not None:
            self._tempo_decorrido_base = float(dec)
            if self._running and not self._paused:
                self._tick_ativo_inicio = time.monotonic()

        if hasattr(self, "_tele_lbls"):
            cph = tele.get("clientes_por_hora")
            media = tele.get("tempo_medio_s")
            eta = tele.get("eta_s")
            self._tele_lbls["cph"].config(text=f"{cph:.1f}/h" if cph is not None else "—")
            self._tele_lbls["media"].config(text=f"{media:.1f}s" if media is not None else "—")
            self._tele_lbls["decorrido"].config(text=_fmt_duracao(dec))
            self._tele_lbls["eta"].config(text=_fmt_duracao(eta))

        ult = tele.get("ultimo_cliente")
        if isinstance(ult, dict) and ult.get("nome") and hasattr(self, "lbl_last"):
            self._ultimo_concluido = ult
            self.lbl_last.config(
                text=(
                    f"Último concluído: {ult.get('nome', '')}  ·  "
                    f"{ult.get('resumo') or ult.get('status_operacional', '')}  ·  "
                    f"{ult.get('horario', '')}"
                )
            )

    def _atualizar_registro_analise(self, reg: dict):
        if not isinstance(reg, dict):
            return
        nome = reg.get("nome", "")
        cpf = reg.get("cpf", "")
        substituido = False
        for i, item in enumerate(self._analises):
            if item.get("cpf") == cpf and item.get("nome") == nome:
                self._analises[i] = reg
                substituido = True
                break
        if not substituido:
            self._analises.append(reg)
        if self._cur_tab == "Resultados":
            self._aplicar_filtros_tabela()

    def _poll(self):
        processados = 0
        try:
            while processados < 60:
                self._handle(bot._status_queue.get_nowait())
                processados += 1
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _handle(self, msg: dict):
        t = msg.get("type", "")

        if t == "init_stats":
            metricas = msg.get("metricas")
            if isinstance(metricas, dict):
                self._aplicar_metricas(metricas)
            else:
                # Compatibilidade com payloads legados / testes unitários
                total = int(msg.get("total", 0))
                feitos = int(msg.get("feitos", 0))
                sim = int(msg.get("sim", 0))
                nao = int(msg.get("nao", 0))
                pend = int(msg.get("pendentes", 0))
                erros = int(msg.get("erros", 0))
                validos = max(feitos - erros - pend, 0)
                legado = {
                    "total": total,
                    "processados": feitos,
                    "aguardando": max(total - feitos, 0),
                    "com_oportunidade": sim,
                    "oportunidade_120x": sim,
                    "oportunidade_144x": sim,
                    "sem_oportunidade": nao,
                    "sem_contratos": 0,
                    "margem_insuficiente": 0,
                    "pendentes": pend,
                    "erros": erros,
                    "validos": validos,
                    "taxa_sucesso_tecnico": round(validos / feitos * 100, 1) if feitos else None,
                    "taxa_aproveitamento": round(sim / validos * 100, 1) if validos else None,
                }
                self._aplicar_metricas(legado)
            if isinstance(msg.get("telemetria"), dict):
                self._aplicar_telemetria(msg["telemetria"])

        elif t == "aguardando_login":
            self._set_status("Aguardando login", True)
            self.lbl_cur.config(text="Cliente atual: —  ·  Etapa: aguardando acesso ao portal")
            self._ilog("Aguardando acesso ao portal Santander.", nivel="INFO")

        elif t == "portal_502":
            self._running = False
            self._paused = False
            self._tick_ativo_inicio = None
            self._upd_btns()
            self._set_status("Portal indisponível (502)", False)
            self.lbl_cur.config(text="Portal retornou HTTP 502. Tente abrir manualmente e clique em Iniciar.")
            self._ilog("Portal respondeu com HTTP 502. Lote interrompido com segurança.", nivel="ERRO")

        elif t == "otp_needed":
            self._set_status("Aguardando OTP", True)
            self._ilog("OTP solicitado pelo portal — insira ao lado.", nivel="AVISO")
            self._otp_limpar()

        elif t == "login_ok":
            bot._start_event.set()
            self._set_status("Rodando", True)
            self._ilog("Login realizado com sucesso.", nivel="SUCESSO")

        elif t == "sessao_expirada":
            self._set_status("Sessão expirada", True)
            self._ilog("Sessão expirada — recuperando acesso ao portal...", nivel="AVISO")

        elif t == "rodando":
            self._set_status("Rodando", True)
            self.lbl_cur.config(text="Cliente atual: preparando próxima consulta...")

        elif t == "progress":
            nome = msg.get("nome", "")
            cpf = msg.get("cpf", "")
            status = msg.get("status", "")
            etapa = msg.get("etapa", "")
            nivel = msg.get("nivel", "INFO")
            resumo = msg.get("resumo", "")

            if isinstance(msg.get("metricas"), dict):
                self._aplicar_metricas(msg["metricas"])
            else:
                total = int(msg.get("total", self._total or 1))
                sim = int(msg.get("sim", 0))
                nao = int(msg.get("nao", 0))
                pend = int(msg.get("pendentes", 0))
                erros = int(msg.get("erros", 0))
                feitos = sim + nao + pend + erros
                self._pb_set(feitos, total)

            if isinstance(msg.get("telemetria"), dict):
                self._aplicar_telemetria(msg["telemetria"])

            if isinstance(msg.get("registro"), dict):
                self._atualizar_registro_analise(msg["registro"])

            if status == "Processando...":
                self._etapa_atual = etapa or "Consultando portal"
                self.lbl_cur.config(text=f"Cliente atual: {nome} ({cpf})  ·  Etapa: {self._etapa_atual}")
                if etapa == "Verificando sessão":
                    self._ilog(f"Consultando {nome} ({cpf})...", nivel="INFO")
            else:
                det = resumo or (_resumo_prazos(msg["comparacao"]) if msg.get("comparacao") else status)
                self.lbl_cur.config(text=f"Último processado: {nome}  ·  {status}")
                self._ilog(f"{nome} — {det}", nivel=nivel)

        elif t == "log":
            self._ilog(msg.get("msg", ""), nivel=msg.get("nivel", "INFO"))

        elif t == "stopped":
            if self._tick_ativo_inicio is not None:
                self._tempo_decorrido_base += time.monotonic() - self._tick_ativo_inicio
                self._tick_ativo_inicio = None
            self._running = False
            self._paused = False
            self._upd_btns()
            self._set_status("Parado", False)
            if isinstance(msg.get("metricas"), dict):
                self._aplicar_metricas(msg["metricas"])
            if isinstance(msg.get("telemetria"), dict):
                self._aplicar_telemetria(msg["telemetria"])
            self._carregar_estado_inicial()
            self._ilog("Processamento finalizado.", nivel="INFO")
            if msg.get("motivo") == "concluido":
                self._summary()

    # ═══════════════════════════ HELPERS VISUAIS ══════════════════════════════
    def _pb_track(self, _ev=None):
        w, h = self._pb.winfo_width(), self._pb.winfo_height()
        self._pb.delete("track")
        if w > 4:
            _round_rect(self._pb, 0, 0, w, h, h / 2, fill=BDR, outline="", tags="track")
            self._pb.tag_lower("track")

    def _pb_set(self, done: int, total: int):
        fracao = min(done / total, 1.0) if total > 0 else 0.0
        self.lbl_pct.config(text=f"{done} / {total}  —  {int(fracao * 100)}%")
        self._pb.update_idletasks()
        w, h = self._pb.winfo_width(), self._pb.winfo_height()
        self._pb.delete("fill")
        if w > 10 and fracao > 0:
            fw = max(h, int(w * fracao))
            _round_rect(self._pb, 0, 0, fw, h, h / 2, fill=R, outline="", tags="fill")

    def _summary(self):
        m = self._metricas or {}
        files = "\n".join(
            f"  • {os.path.abspath(f)}"
            for f in [bot.RESULTADO_XLSX, bot.RESULTADO_CSV, bot.COM_REFIN_XLSX, bot.COM_REFIN_CSV]
            if os.path.exists(f)
        )
        messagebox.showinfo(
            "Concluído — ArqueiroBot",
            f"Processamento finalizado!\n\n"
            f"  Processados:         {m.get('processados', 0)} / {m.get('total', 0)}\n"
            f"  Com oportunidade:    {m.get('com_oportunidade', 0)} "
            f"(120x: {m.get('oportunidade_120x', 0)} | 144x: {m.get('oportunidade_144x', 0)})\n"
            f"  Sem oportunidade:    {m.get('sem_oportunidade', 0)}\n"
            f"  Sem contratos:       {m.get('sem_contratos', 0)}\n"
            f"  Margem insuficiente: {m.get('margem_insuficiente', 0)}\n"
            f"  Pendentes:           {m.get('pendentes', 0)}\n"
            f"  Erros:               {m.get('erros', 0)}\n\n"
            + (f"Arquivos gerados:\n{files}" if files else ""),
            parent=self.root,
        )


# ═══════════════════════════ ENTRY ════════════════════════════════════════════
def main():
    root = tk.Tk()
    BotGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()

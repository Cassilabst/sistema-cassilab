import re
import sqlite3
from datetime import date, datetime
import pandas as pd
import streamlit as st


OPCOES_CARGA = [
    "4kg",
    "6kg",
    "8kg",
    "12kg",
    "20kg",
    "10L",
    "20L - Sobre rodas",
    "30kg - Sobre rodas",
    "50kg - Sobre rodas",
    "70kg - Sobre rodas",
    "50L - Sobre rodas",
    "75L - Sobre rodas",
    "100L - Sobre rodas",
]


def padronizar_carga(carga_str: str) -> str:
    """Garante '- Sobre rodas' para capacidades > 20kg ou >= 20L."""
    texto = (carga_str or "").strip()
    if not texto:
        return ""
    match = re.match(r"^\s*(\d+(?:[.,]\d+)?)\s*(kg|l)\b", texto, flags=re.IGNORECASE)
    if match:
        valor = float(match.group(1).replace(",", "."))
        unidade = "kg" if match.group(2).lower() == "kg" else "L"
        base = f"{match.group(1).replace(',', '.')}{unidade}"
        sobre_rodas = (unidade == "kg" and valor > 20) or (unidade == "L" and valor >= 20)
        if sobre_rodas:
            return f"{base} - Sobre rodas"
        return base
    return texto

def _somar_anos(dt: date, anos: int) -> date:
    """Soma N anos à data informada, tratando 29/02 -> 28/02."""
    ano_destino = dt.year + anos
    try:
        return dt.replace(year=ano_destino)
    except ValueError:
        return dt.replace(year=ano_destino, month=2, day=28)


def calcular_status_por_data(data_str: str) -> str:
    """Retorna 'Válido', 'X Dias para vencer' ou 'Vencido' a partir de DD/MM/AAAA."""
    if not data_str or not str(data_str).strip():
        return "Vencido"
    try:
        dt_val = datetime.strptime(str(data_str).strip(), "%d/%m/%Y").date()
    except ValueError:
        return "Vencido"

    dias = (dt_val - date.today()).days
    if dias < 0:
        return "Vencido"
    if dias <= 30:
        return f"{dias} Dias para vencer"
    return "Válido"


def calcular_status_recarga(data_validade_str: str) -> str:
    """Calcula o status da recarga a partir da data DD/MM/AAAA."""
    return calcular_status_por_data(data_validade_str)


def calcular_status_teste_hidrostatico(data_prox_th_str: str) -> str:
    """Calcula automaticamente o status do teste hidrostático pela próxima data."""
    return calcular_status_por_data(data_prox_th_str)


def _parse_data_br(data_str: str, padrao: date) -> date:
    if not data_str or not str(data_str).strip():
        return padrao
    try:
        return datetime.strptime(str(data_str).strip(), "%d/%m/%Y").date()
    except ValueError:
        return padrao


def _renumerar_empresa(cursor, empresa_id: str):
    """Mantém a coluna NUM em ordem sequencial (1, 2, 3...) por empresa."""
    cursor.execute(
        "SELECT id FROM extintores WHERE empresa_id = ? ORDER BY num ASC, id ASC",
        (empresa_id,),
    )
    ids = [row[0] for row in cursor.fetchall()]
    for idx, reg_id in enumerate(ids, start=1):
        cursor.execute(
            "UPDATE extintores SET num = ? WHERE id = ?",
            (idx, reg_id),
        )


def init_extintores_db(db_path: str = "sst_sistema.db"):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS extintores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            empresa_id TEXT NOT NULL,
            num INTEGER NOT NULL,
            local_extintor TEXT NOT NULL,
            tipo_extintor TEXT NOT NULL,
            carga TEXT NOT NULL,
            data_recarga TEXT NOT NULL,
            validade_recarga TEXT NOT NULL,
            proxima_recarga TEXT NOT NULL,
            data_ultimo_teste_hidrostatico TEXT,
            status_teste_hidrostatico TEXT NOT NULL,
            data_proximo_teste_hidrostatico TEXT,
            observacoes TEXT,
            criado_em TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_extintores_empresa
        ON extintores (empresa_id)
    """)

    conn.commit()
    conn.close()


def _proximo_num_empresa(cursor, empresa_id: str) -> int:
    cursor.execute(
        "SELECT COALESCE(MAX(num), 0) + 1 FROM extintores WHERE empresa_id = ?",
        (empresa_id,),
    )
    return int(cursor.fetchone()[0])


def inserir_extintor(
    empresa_id: str,
    local_extintor: str,
    tipo_extintor: str,
    carga: str,
    data_recarga: str,
    validade_recarga: str | None = None,
    proxima_recarga: str | None = None,
    data_ultimo_teste_hidrostatico: str = "",
    status_teste_hidrostatico: str | None = None,
    data_proximo_teste_hidrostatico: str = "",
    observacoes: str = "",
    db_path: str = "sst_sistema.db",
) -> int:
    carga_fmt = padronizar_carga(carga)

    dt_rec = _parse_data_br(data_recarga, date.today())
    data_rec_fmt = dt_rec.strftime("%d/%m/%Y")
    prox_rec_fmt = _somar_anos(dt_rec, 1).strftime("%d/%m/%Y")
    val_rec_status = calcular_status_recarga(prox_rec_fmt)

    dt_ult_th = _parse_data_br(data_ultimo_teste_hidrostatico, date.today())
    ult_th_fmt = dt_ult_th.strftime("%d/%m/%Y")
    prox_th_fmt = _somar_anos(dt_ult_th, 5).strftime("%d/%m/%Y")
    status_th = calcular_status_teste_hidrostatico(prox_th_fmt)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    num = _proximo_num_empresa(cursor, empresa_id)
    criado_em = datetime.now().isoformat(timespec="seconds")

    cursor.execute("""
        INSERT INTO extintores (
            empresa_id,
            num,
            local_extintor,
            tipo_extintor,
            carga,
            data_recarga,
            validade_recarga,
            proxima_recarga,
            data_ultimo_teste_hidrostatico,
            status_teste_hidrostatico,
            data_proximo_teste_hidrostatico,
            observacoes,
            criado_em
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        empresa_id,
        num,
        local_extintor.strip(),
        tipo_extintor.strip(),
        carga_fmt,
        data_rec_fmt,
        val_rec_status,
        prox_rec_fmt,
        ult_th_fmt,
        status_th,
        prox_th_fmt,
        observacoes.strip(),
        criado_em,
    ))

    novo_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return novo_id


def atualizar_extintor(
    extintor_id: int,
    empresa_id: str,
    local_extintor: str,
    tipo_extintor: str,
    carga: str,
    data_recarga: str,
    data_ultimo_teste_hidrostatico: str = "",
    data_proximo_teste_hidrostatico: str = "",
    observacoes: str = "",
    db_path: str = "sst_sistema.db",
):
    carga_fmt = padronizar_carga(carga)

    dt_rec = _parse_data_br(data_recarga, date.today())
    data_rec_fmt = dt_rec.strftime("%d/%m/%Y")
    prox_rec_fmt = _somar_anos(dt_rec, 1).strftime("%d/%m/%Y")
    val_rec_status = calcular_status_recarga(prox_rec_fmt)

    dt_ult_th = _parse_data_br(data_ultimo_teste_hidrostatico, date.today())
    ult_th_fmt = dt_ult_th.strftime("%d/%m/%Y")
    prox_th_fmt = _somar_anos(dt_ult_th, 5).strftime("%d/%m/%Y")
    status_th = calcular_status_teste_hidrostatico(prox_th_fmt)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE extintores
        SET local_extintor = ?,
            tipo_extintor = ?,
            carga = ?,
            data_recarga = ?,
            validade_recarga = ?,
            proxima_recarga = ?,
            data_ultimo_teste_hidrostatico = ?,
            status_teste_hidrostatico = ?,
            data_proximo_teste_hidrostatico = ?,
            observacoes = ?
        WHERE id = ? AND empresa_id = ?
    """, (
        local_extintor.strip(),
        tipo_extintor.strip(),
        carga_fmt,
        data_rec_fmt,
        val_rec_status,
        prox_rec_fmt,
        ult_th_fmt,
        status_th,
        prox_th_fmt,
        observacoes.strip(),
        extintor_id,
        empresa_id,
    ))

    conn.commit()
    conn.close()


def excluir_extintor(extintor_id: int, empresa_id: str, db_path: str = "sst_sistema.db"):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute(
        "DELETE FROM extintores WHERE id = ? AND empresa_id = ?",
        (extintor_id, empresa_id),
    )
    _renumerar_empresa(cursor, empresa_id)

    conn.commit()
    conn.close()


def listar_extintores_por_empresa(empresa_id: str, db_path: str = "sst_sistema.db") -> list[dict]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT *
        FROM extintores
        WHERE empresa_id = ?
        ORDER BY num ASC
    """, (empresa_id,))

    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def formatar_indicador_status(status: str) -> str:
    """Adiciona bolinha verde/amarela/vermelha conforme o status."""
    texto = (status or "").strip()
    texto_lower = texto.lower()

    if "vencido" in texto_lower:
        return f"🔴 {texto}"
    if "dias para vencer" in texto_lower:
        return f"🟡 {texto}"
    if "válido" in texto_lower or "valido" in texto_lower:
        return f"🟢 {texto}"
    return texto


def render_dashboard_extintores(registros: list[dict]):
    st.markdown("### 📊 Dashboard — Controle de Extintores")

    if not registros:
        st.info("Não há dados de extintores para exibir no dashboard desta empresa.")
        return

    df = pd.DataFrame(registros).copy()
    df["carga"] = df["carga"].apply(padronizar_carga)

    df["_status_recarga"] = df["proxima_recarga"].apply(calcular_status_recarga)
    df["_status_th"] = df["data_proximo_teste_hidrostatico"].apply(calcular_status_teste_hidrostatico)

    total = len(df)
    rec_validos = int((df["_status_recarga"] == "Válido").sum())
    rec_a_vencer = int(df["_status_recarga"].str.contains("Dias para vencer", na=False).sum())
    rec_vencidos = int((df["_status_recarga"] == "Vencido").sum())
    th_vencidos = int((df["_status_th"] == "Vencido").sum())

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total de Extintores", total)
    c2.metric("Recargas Válidas", rec_validos)
    c3.metric("A Vencer (≤ 30 dias)", rec_a_vencer)
    c4.metric("Recargas Vencidas", rec_vencidos)
    c5.metric("Teste Hidro. Vencido", th_vencidos)

    st.divider()

    col_esq, col_dir = st.columns(2)

    with col_esq:
        st.markdown("**Quantidade por Tipo de Extintor**")
        st.bar_chart(df["tipo_extintor"].value_counts())

    with col_dir:
        st.markdown("**Situação das Recargas**")
        st.bar_chart(df["_status_recarga"].value_counts())

    st.divider()

    st.markdown("**⚠️ Extintores que Requerem Atenção (Recarga ou Teste Hidrostático)**")
    criticos = df[
        (df["_status_recarga"] != "Válido") | (df["_status_th"] != "Válido")
    ].copy()

    if criticos.empty:
        st.success("🟢 Todos os extintores desta empresa estão com recarga e teste hidrostático regulares.")
    else:
        criticos["VALIDADE DA RECARGA"] = criticos["_status_recarga"].apply(formatar_indicador_status)
        criticos["STATUS DO TESTE HIDROSTÁTICO"] = criticos["_status_th"].apply(formatar_indicador_status)

        df_criticos_view = pd.DataFrame({
            "NÚM": criticos["num"],
            "LOCAL DO EXTINTOR": criticos["local_extintor"],
            "TIPO DO EXTINTOR": criticos["tipo_extintor"],
            "CARGA": criticos["carga"],
            "VALIDADE DA RECARGA": criticos["VALIDADE DA RECARGA"],
            "PRÓXIMA RECARGA": criticos["proxima_recarga"],
            "STATUS DO TESTE HIDROSTÁTICO": criticos["STATUS DO TESTE HIDROSTÁTICO"],
            "PRÓXIMO TESTE HIDRO.": criticos["data_proximo_teste_hidrostatico"],
        })
        st.dataframe(df_criticos_view, use_container_width=True, hide_index=True)


def render_controle_extintores(
    perfil_usuario: str,
    empresa_usuario_id: str | None = None,
    lista_empresas: list[dict] | None = None,
    db_path: str = "sst_sistema.db",
):
    """
    perfil_usuario: 'admin' ou 'cliente'
    empresa_usuario_id: ID/CNPJ da empresa quando perfil_usuario == 'cliente'
    lista_empresas: lista de dicts [{'id': '...', 'nome': '...'}] para o Admin escolher
    """
    init_extintores_db(db_path)

    if "extintores_view" not in st.session_state:
        st.session_state.extintores_view = "tabela"

    col_titulo, col_btn = st.columns([4, 1])
    with col_titulo:
        st.subheader("🧯 Controle de Extintores")
    with col_btn:
        if st.session_state.extintores_view == "tabela":
            if st.button("📊 Dashboard", use_container_width=True):
                st.session_state.extintores_view = "dashboard"
                st.rerun()
        else:
            if st.button("📋 Voltar à Tabela", use_container_width=True):
                st.session_state.extintores_view = "tabela"
                st.rerun()

    if (perfil_usuario or "").lower() == "admin":
        if not lista_empresas:
            st.warning("Nenhuma empresa cadastrada para seleção.")
            return
        opcoes = {emp["nome"]: emp["id"] for emp in lista_empresas}
        empresa_nome = st.selectbox("Selecione a Empresa:", list(opcoes.keys()))
        empresa_ativa_id = opcoes[empresa_nome]
    else:
        if not empresa_usuario_id:
            st.error("Empresa não identificada para o usuário logado.")
            return
        empresa_ativa_id = empresa_usuario_id

    registros = listar_extintores_por_empresa(empresa_ativa_id, db_path=db_path)

    if st.session_state.extintores_view == "dashboard":
        render_dashboard_extintores(registros)
        return

    tipos_extintor = [
        "Pó químico BC",
        "Pó químico ABC",
        "Água",
        "Dióxido de carbono (CO2)",
        "Espuma Mecânica",
        "Outro",
    ]

    # Formulário de Cadastro (Próxima recarga = +1 ano | Próximo teste hidrostático = +5 anos)
    with st.expander("➕ Cadastrar Novo Extintor", expanded=False):
        with st.form("form_novo_extintor", clear_on_submit=True):
            c1, c2, c3 = st.columns([2, 2, 2])
            local_extintor = c1.text_input("Local do Extintor *", placeholder="Ex.: Almoxarifado mezanino")
            tipo_extintor = c2.selectbox("Tipo do Extintor *", tipos_extintor)
            carga = c3.selectbox("Carga (Peso / Litros) *", OPCOES_CARGA)

            c4, c5 = st.columns(2)
            dt_recarga = c4.date_input("Data da Recarga * (Próxima = +1 ano)", format="DD/MM/YYYY")
            dt_ultimo_th = c5.date_input("Data do Último Teste Hidrostático * (Próximo = +5 anos)", format="DD/MM/YYYY")

            observacoes = st.text_input("Observações", placeholder="Opcional")

            submitted = st.form_submit_button("Salvar Extintor", type="primary")
            if submitted:
                if not local_extintor.strip():
                    st.error("Preencha o campo obrigatório: Local do Extintor.")
                else:
                    inserir_extintor(
                        empresa_id=empresa_ativa_id,
                        local_extintor=local_extintor,
                        tipo_extintor=tipo_extintor,
                        carga=carga,
                        data_recarga=dt_recarga.strftime("%d/%m/%Y"),
                        data_ultimo_teste_hidrostatico=dt_ultimo_th.strftime("%d/%m/%Y"),
                        observacoes=observacoes,
                        db_path=db_path,
                    )
                    st.success("Extintor cadastrado com sucesso! Recarga (+1 ano) e teste hidrostático (+5 anos) calculados.")
                    st.rerun()

    if not registros:
        st.info("Nenhum extintor cadastrado para esta empresa.")
        return

    # Seleção para Editar ou Excluir
    st.markdown("#### ✏️ Editar ou Excluir Extintor")
    mapa_selecao = {
        f"Nº {r['num']} — {r['local_extintor']} ({r['tipo_extintor']} - {padronizar_carga(r['carga'])})": r
        for r in registros
    }
    chave_selecionada = st.selectbox(
        "Selecione o extintor:",
        list(mapa_selecao.keys()),
        key=f"sel_extintor_{empresa_ativa_id}",
    )
    reg_sel = mapa_selecao[chave_selecionada]

    idx_tipo = tipos_extintor.index(reg_sel["tipo_extintor"]) if reg_sel["tipo_extintor"] in tipos_extintor else 0
    carga_atual = padronizar_carga(reg_sel.get("carga") or OPCOES_CARGA[0])
    opcoes_carga_edicao = list(OPCOES_CARGA)
    if carga_atual not in opcoes_carga_edicao:
        opcoes_carga_edicao.insert(0, carga_atual)
    idx_carga = opcoes_carga_edicao.index(carga_atual)

    dt_rec_atual = _parse_data_br(reg_sel.get("data_recarga", ""), date.today())
    dt_ult_th_atual = _parse_data_br(reg_sel.get("data_ultimo_teste_hidrostatico", ""), date.today())

    with st.form(f"form_editar_extintor_{reg_sel['id']}"):
        e1, e2, e3 = st.columns([2, 2, 2])
        edit_local = e1.text_input("Local do Extintor *", value=reg_sel.get("local_extintor", ""))
        edit_tipo = e2.selectbox("Tipo do Extintor *", tipos_extintor, index=idx_tipo)
        edit_carga = e3.selectbox("Carga (Peso / Litros) *", opcoes_carga_edicao, index=idx_carga)

        e4, e5 = st.columns(2)
        edit_dt_recarga = e4.date_input("Data da Recarga * (Próxima = +1 ano)", value=dt_rec_atual, format="DD/MM/YYYY")
        edit_dt_ultimo_th = e5.date

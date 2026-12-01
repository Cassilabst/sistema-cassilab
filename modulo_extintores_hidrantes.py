import sqlite3
from datetime import date, datetime
import pandas as pd
import streamlit as st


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


def calcular_status_recarga(data_validade_str: str) -> str:
    """Retorna 'Válido', 'Vencido' ou 'X Dias para vencer' a partir de DD/MM/AAAA."""
    if not data_validade_str:
        return "Vencido"
    try:
        dt_val = datetime.strptime(data_validade_str.strip(), "%d/%m/%Y").date()
    except ValueError:
        return "Vencido"

    hoje = date.today()
    dias = (dt_val - hoje).days

    if dias < 0:
        return "Vencido"
    if dias <= 30:
        return f"{dias} Dias para vencer"
    return "Válido"


def inserir_extintor(
    empresa_id: str,
    local_extintor: str,
    tipo_extintor: str,
    carga: str,
    data_recarga: str,
    validade_recarga: str,
    proxima_recarga: str,
    data_ultimo_teste_hidrostatico: str = "",
    status_teste_hidrostatico: str = "Válido",
    data_proximo_teste_hidrostatico: str = "",
    observacoes: str = "",
    db_path: str = "sst_sistema.db",
) -> int:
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
        carga.strip(),
        data_recarga.strip(),
        validade_recarga.strip(),
        proxima_recarga.strip(),
        data_ultimo_teste_hidrostatico.strip(),
        status_teste_hidrostatico.strip(),
        data_proximo_teste_hidrostatico.strip(),
        observacoes.strip(),
        criado_em,
    ))

    novo_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return novo_id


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

    status_rec_raw = df["proxima_recarga"].apply(calcular_status_recarga)
    status_th_raw = df["data_proximo_teste_hidrostatico"].apply(
        lambda d: "Vencido" if calcular_status_recarga(d) == "Vencido" else "Válido"
    )

    df["_status_recarga"] = status_rec_raw
    df["_status_th"] = status_th_raw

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
        (df["_status_recarga"] != "Válido") | (df["_status_th"] == "Vencido")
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

    with st.expander("➕ Cadastrar Novo Extintor", expanded=False):
        with st.form("form_novo_extintor", clear_on_submit=True):
            c1, c2, c3 = st.columns([2, 2, 1])
            local_extintor = c1.text_input("Local do Extintor *", placeholder="Ex.: Almoxarifado mezanino")
            tipo_extintor = c2.selectbox(
                "Tipo do Extintor *",
                [
                    "Pó químico BC",
                    "Pó químico ABC",
                    "Água",
                    "Dióxido de carbono (CO2)",
                    "Espuma Mecânica",
                    "Outro",
                ],
            )
            carga = c3.text_input("Carga *", placeholder="Ex.: 4kg / 10L")

            c4, c5, c6 = st.columns(3)
            dt_recarga = c4.date_input("Data da Recarga *", format="DD/MM/YYYY")
            dt_prox_recarga = c5.date_input("Próxima Recarga *", format="DD/MM/YYYY")
            dt_ultimo_th = c6.date_input("Data do Último Teste Hidrostático", format="DD/MM/YYYY")

            c7, c8 = st.columns([1, 2])
            dt_prox_th = c7.date_input("Data do Próximo Teste Hidrostático", format="DD/MM/YYYY")
            observacoes = c8.text_input("Observações", placeholder="Opcional")

            submitted = st.form_submit_button("Salvar Extintor", type="primary")
            if submitted:
                if not local_extintor.strip() or not carga.strip():
                    st.error("Preencha os campos obrigatórios: Local do Extintor e Carga.")
                else:
                    validade_rec_str = dt_prox_recarga.strftime("%d/%m/%Y")
                    status_rec = calcular_status_recarga(validade_rec_str)

                    status_th_bruto = calcular_status_recarga(dt_prox_th.strftime("%d/%m/%Y"))
                    status_th = "Vencido" if status_th_bruto == "Vencido" else "Válido"

                    inserir_extintor(
                        empresa_id=empresa_ativa_id,
                        local_extintor=local_extintor,
                        tipo_extintor=tipo_extintor,
                        carga=carga,
                        data_recarga=dt_recarga.strftime("%d/%m/%Y"),
                        validade_recarga=status_rec,
                        proxima_recarga=validade_rec_str,
                        data_ultimo_teste_hidrostatico=dt_ultimo_th.strftime("%d/%m/%Y"),
                        status_teste_hidrostatico=status_th,
                        data_proximo_teste_hidrostatico=dt_prox_th.strftime("%d/%m/%Y"),
                        observacoes=observacoes,
                        db_path=db_path,
                    )
                    st.success("Extintor cadastrado com sucesso!")
                    st.rerun()

    if not registros:
        st.info("Nenhum extintor cadastrado para esta empresa.")
        return

    df = pd.DataFrame(registros)
    df["VALIDADE DA RECARGA"] = df["proxima_recarga"].apply(
        lambda d: formatar_indicador_status(calcular_status_recarga(d))
    )
    df["STATUS DO TESTE HIDROSTÁTICO"] = df["data_proximo_teste_hidrostatico"].apply(
        lambda d: formatar_indicador_status(
            "Vencido" if calcular_status_recarga(d) == "Vencido" else "Válido"
        )
    )

    df_exibicao = pd.DataFrame({
        "NÚM": df["num"],
        "LOCAL DO EXTINTOR": df["local_extintor"],
        "TIPO DO EXTINTOR": df["tipo_extintor"],
        "CARGA": df["carga"],
        "DATA DA RECARGA": df["data_recarga"],
        "VALIDADE DA RECARGA": df["VALIDADE DA RECARGA"],
        "PRÓXIMA RECARGA": df["proxima_recarga"],
        "DATA DO ÚLTIMO TESTE HIDROSTÁTICO": df["data_ultimo_teste_hidrostatico"],
        "STATUS DO TESTE HIDROSTÁTICO": df["STATUS DO TESTE HIDROSTÁTICO"],
        "DATA DO PRÓXIMO TESTE HIDROSTÁTICO": df["data_proximo_teste_hidrostatico"],
        "OBSERVAÇÕES": df["observacoes"],
    })

    st.dataframe(df_exibicao, use_container_width=True, hide_index=True)

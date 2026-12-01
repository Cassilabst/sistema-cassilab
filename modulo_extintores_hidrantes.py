import re
import sqlite3
from datetime import date, datetime
import pandas as pd
import streamlit as st


OPCOES_CARGA = [
    "N/A",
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

TIPOS_EXTINTOR = [
    "Pó químico BC",
    "Pó químico ABC",
    "Água",
    "Dióxido de carbono (CO2)",
    "Espuma Mecânica",
    "Mangueira",
    "Outro",
]


def padronizar_carga(carga_str: str) -> str:
    """Garante '- Sobre rodas' para capacidades > 20kg ou >= 20L e preserva 'N/A'."""
    texto = (carga_str or "").strip()
    if not texto:
        return ""
    if texto.upper() == "N/A":
        return "N/A"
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


@st.dialog("✏️ Editar Extintor / Mangueira")
def _dialog_editar_extintor(reg: dict, empresa_id: str, db_path: str):
    st.caption(f"Item Nº {reg['num']}")

    idx_tipo = TIPOS_EXTINTOR.index(reg["tipo_extintor"]) if reg["tipo_extintor"] in TIPOS_EXTINTOR else 0
    carga_atual = padronizar_carga(reg.get("carga") or OPCOES_CARGA[0])
    opcoes_carga_edicao = list(OPCOES_CARGA)
    if carga_atual not in opcoes_carga_edicao:
        opcoes_carga_edicao.insert(0, carga_atual)
    idx_carga = opcoes_carga_edicao.index(carga_atual)

    dt_rec_atual = _parse_data_br(reg.get("data_recarga", ""), date.today())
    dt_ult_th_atual = _parse_data_br(reg.get("data_ultimo_teste_hidrostatico", ""), date.today())

    with st.form(f"popup_editar_extintor_{reg['id']}"):
        edit_local = st.text_input("Local do Extintor *", value=reg.get("local_extintor", ""))

        c1, c2 = st.columns(2)
        edit_tipo = c1.selectbox("Tipo de Extintor/Mangueiras *", TIPOS_EXTINTOR, index=idx_tipo)
        edit_carga = c2.selectbox("Carga (Peso / Litros) *", opcoes_carga_edicao, index=idx_carga)

        c3, c4 = st.columns(2)
        edit_dt_recarga = c3.date_input(
            "Data da Recarga * (+1 ano)",
            value=dt_rec_atual,
            format="DD/MM/YYYY",
        )
        edit_dt_ultimo_th = c4.date_input(
            "Último Teste Hidrostático * (+5 anos)",
            value=dt_ult_th_atual,
            format="DD/MM/YYYY",
        )

        edit_obs = st.text_input("Observações", value=reg.get("observacoes") or "")

        b_salvar, b_fechar = st.columns(2)
        salvar = b_salvar.form_submit_button("💾 Salvar", type="primary", use_container_width=True)
        fechar = b_fechar.form_submit_button("Cancelar", use_container_width=True)

        if salvar:
            if not edit_local.strip():
                st.error("Preencha o campo obrigatório: Local do Extintor.")
            else:
                atualizar_extintor(
                    extintor_id=int(reg["id"]),
                    empresa_id=empresa_id,
                    local_extintor=edit_local,
                    tipo_extintor=edit_tipo,
                    carga=edit_carga,
                    data_recarga=edit_dt_recarga.strftime("%d/%m/%Y"),
                    data_ultimo_teste_hidrostatico=edit_dt_ultimo_th.strftime("%d/%m/%Y"),
                    observacoes=edit_obs,
                    db_path=db_path,
                )
                st.session_state.extintor_confirmar_excluir_id = None
                st.rerun()

        if fechar:
            st.rerun()


def render_dashboard_extintores(registros: list[dict]):
    st.markdown("### 📊 Dashboard — Controle de Extintores e Mangueiras")

    if not registros:
        st.info("Não há dados de extintores/mangueiras para exibir no dashboard desta empresa.")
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
    c1.metric("Total de Itens", total)
    c2.metric("Recargas Válidas", rec_validos)
    c3.metric("A Vencer (≤ 30 dias)", rec_a_vencer)
    c4.metric("Recargas Vencidas", rec_vencidos)
    c5.metric("Teste Hidro. Vencido", th_vencidos)

    st.divider()

    col_esq, col_dir = st.columns(2)

    with col_esq:
        st.markdown("**Quantidade por Tipo de Extintor/Mangueiras**")
        st.bar_chart(df["tipo_extintor"].value_counts())

    with col_dir:
        st.markdown("**Situação das Recargas**")
        st.bar_chart(df["_status_recarga"].value_counts())

    st.divider()

    st.markdown("**⚠️ Itens que Requerem Atenção (Recarga ou Teste Hidrostático)**")
    criticos = df[
        (df["_status_recarga"] != "Válido") | (df["_status_th"] != "Válido")
    ].copy()

    if criticos.empty:
        st.success("🟢 Todos os itens desta empresa estão com recarga e teste hidrostático regulares.")
    else:
        criticos["VALIDADE DA RECARGA"] = criticos["_status_recarga"].apply(formatar_indicador_status)
        criticos["STATUS DO TESTE HIDROSTÁTICO"] = criticos["_status_th"].apply(formatar_indicador_status)

        df_criticos_view = pd.DataFrame({
            "NÚM": criticos["num"],
            "LOCAL DO EXTINTOR": criticos["local_extintor"],
            "TIPO DE EXTINTOR/MANGUEIRAS": criticos["tipo_extintor"],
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
    empresa_usuario_id: ID/CNPJ da empresa selecionada no menu principal
    lista_empresas: mantido por compatibilidade de assinatura
    """
    init_extintores_db(db_path)

    if "extintores_view" not in st.session_state:
        st.session_state.extintores_view = "tabela"
    if "extintor_confirmar_excluir_id" not in st.session_state:
        st.session_state.extintor_confirmar_excluir_id = None

    col_titulo, col_btn = st.columns([4, 1])
    with col_titulo:
        st.subheader("🧯 Controle de Extintores e Mangueiras")
    with col_btn:
        if st.session_state.extintores_view == "tabela":
            if st.button("📊 Dashboard", use_container_width=True):
                st.session_state.extintores_view = "dashboard"
                st.session_state.extintor_confirmar_excluir_id = None
                st.rerun()
        else:
            if st.button("📋 Voltar à Tabela", use_container_width=True):
                st.session_state.extintores_view = "tabela"
                st.rerun()

    if not empresa_usuario_id:
        st.warning("Selecione uma empresa no menu principal.")
        return

    empresa_ativa_id = str(empresa_usuario_id)
    registros = listar_extintores_por_empresa(empresa_ativa_id, db_path=db_path)

    if st.session_state.extintores_view == "dashboard":
        render_dashboard_extintores(registros)
        return

    # 1. Cadastro de Novo Extintor / Mangueira
    with st.expander("➕ Cadastrar Novo Extintor / Mangueira", expanded=False):
        with st.form("form_novo_extintor", clear_on_submit=True):
            c1, c2, c3 = st.columns([2, 2, 2])
            local_extintor = c1.text_input("Local do Extintor *", placeholder="Ex.: Almoxarifado mezanino")
            tipo_extintor = c2.selectbox("Tipo de Extintor/Mangueiras *", TIPOS_EXTINTOR)
            carga = c3.selectbox("Carga (Peso / Litros) *", OPCOES_CARGA)

            c4, c5 = st.columns(2)
            dt_recarga = c4.date_input("Data da Recarga * (Próxima = +1 ano)", format="DD/MM/YYYY")
            dt_ultimo_th = c5.date_input(
                "Data do Último Teste Hidrostático * (Próximo = +5 anos)",
                format="DD/MM/YYYY",
            )

            observacoes = st.text_input("Observações", placeholder="Opcional")

            submitted = st.form_submit_button("Salvar", type="primary")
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
                    st.success("Item cadastrado com sucesso!")
                    st.rerun()

    if not registros:
        st.info("Nenhum extintor ou mangueira cadastrado para esta empresa.")
        return

    df = pd.DataFrame(registros)
    df["carga"] = df["carga"].apply(padronizar_carga)
    df["VALIDADE DA RECARGA"] = df["proxima_recarga"].apply(
        lambda d: formatar_indicador_status(calcular_status_recarga(d))
    )
    df["STATUS DO TESTE HIDROSTÁTICO"] = df["data_proximo_teste_hidrostatico"].apply(
        lambda d: formatar_indicador_status(calcular_status_teste_hidrostatico(d))
    )

    df_tabela = pd.DataFrame({
        "Selecionar": [False] * len(df),
        "_id": df["id"].astype(int),
        "NÚM": df["num"],
        "LOCAL DO EXTINTOR": df["local_extintor"],
        "TIPO DE EXTINTOR/MANGUEIRAS": df["tipo_extintor"],
        "CARGA": df["carga"],
        "DATA DA RECARGA": df["data_recarga"],
        "VALIDADE DA RECARGA": df["VALIDADE DA RECARGA"],
        "PRÓXIMA RECARGA": df["proxima_recarga"],
        "DATA DO ÚLTIMO TESTE HIDROSTÁTICO": df["data_ultimo_teste_hidrostatico"],
        "STATUS DO TESTE HIDROSTÁTICO": df["STATUS DO TESTE HIDROSTÁTICO"],
        "DATA DO PRÓXIMO TESTE HIDROSTÁTICO": df["data_proximo_teste_hidrostatico"],
        "OBSERVAÇÕES": df["observacoes"],
    })

    # 2. Botões Editar e Excluir logo acima da tabela
    col_info, col_edit, col_del = st.columns([4, 1, 1])
    btn_editar = col_edit.button("✏️ Editar", use_container_width=True)
    btn_excluir = col_del.button("🗑️ Excluir", use_container_width=True)

    # 3. Tabela com caixinha para marcar o item
    editor_key = f"grid_extintores_{empresa_ativa_id}_{len(registros)}"
    df_editado = st.data_editor(
        df_tabela,
        use_container_width=True,
        hide_index=True,
        key=editor_key,
        column_config={
            "_id": None,
            "Selecionar": st.column_config.CheckboxColumn("Selecionar", default=False),
        },
        disabled=[
            "NÚM",
            "LOCAL DO EXTINTOR",
            "TIPO DE EXTINTOR/MANGUEIRAS",
            "CARGA",
            "DATA DA RECARGA",
            "VALIDADE DA RECARGA",
            "PRÓXIMA RECARGA",
            "DATA DO ÚLTIMO TESTE HIDROSTÁTICO",
            "STATUS DO TESTE HIDROSTÁTICO",
            "DATA DO PRÓXIMO TESTE HIDROSTÁTICO",
            "OBSERVAÇÕES",
        ],
    )

    selecionados = df_editado[df_editado["Selecionar"] == True]
    ids_selecionados = selecionados["_id"].astype(int).tolist()

    with col_info:
        if len(ids_selecionados) == 1:
            row_sel = selecionados.iloc[0]
            st.caption(f"Selecionado: **Nº {row_sel['NÚM']} — {row_sel['LOCAL DO EXTINTOR']}**")
        elif len(ids_selecionados) > 1:
            st.caption(f"**{len(ids_selecionados)}** itens marcados")
        else:
            st.caption("Marque a caixinha na linha desejada para editar ou excluir.")

    if btn_editar:
        if len(ids_selecionados) == 0:
            st.warning("Marque a caixinha de um item na tabela para editar.")
        elif len(ids_selecionados) > 1:
            st.warning("Marque apenas 1 item para editar.")
        else:
            reg_alvo = next((r for r in registros if int(r["id"]) == ids_selecionados[0]), None)
            if reg_alvo:
                _dialog_editar_extintor(reg_alvo, empresa_ativa_id, db_path)

    if btn_excluir:
        if len(ids_selecionados) == 0:
            st.warning("Marque a caixinha de um item na tabela para excluir.")
        else:
            st.session_state.extintor_confirmar_excluir_id = ids_selecionados

    if st.session_state.extintor_confirmar_excluir_id:
        ids_conf = st.session_state.extintor_confirmar_excluir_id
        st.warning(f"Confirmar exclusão de **{len(ids_conf)}** item(ns)?")
        c_sim, c_nao = st.columns([1, 1])
        if c_sim.button("✅ Sim, excluir", type="primary"):
            for ext_id in ids_conf:
                excluir_extintor(int(ext_id), empresa_ativa_id, db_path=db_path)
            st.session_state.extintor_confirmar_excluir_id = None
            st.success("Item(ns) excluído(s) e numeração atualizada!")
            st.rerun()
        if c_nao.button("❌ Cancelar"):
            st.session_state.extintor_confirmar_excluir_id = None
            st.rerun()

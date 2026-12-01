import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
import streamlit.components.v1 as components

from modulo_extintores_hidrantes import (
    calcular_status_recarga,
    calcular_status_teste_hidrostatico,
    formatar_indicador_status,
    init_extintores_db,
    padronizar_carga,
)


def obter_dados_empresa_relatorio(DB_NAME, empresa_nome):
    if not empresa_nome or empresa_nome == "Todas as Empresas":
        return "Consolidado Geral / Múltiplas Empresas", ""
    conn = sqlite3.connect(DB_NAME, timeout=10.0)
    cnpj = "Não informado"
    logo_b64 = ""
    try:
        cursor = conn.cursor()
        for tabela in ["empresas", "clientes", "cad_empresas", "base_empresas"]:
            try:
                cursor.execute(f"SELECT * FROM {tabela}")
                rows = cursor.fetchall()
                col_names = [description[0].lower() for description in cursor.description]
                name_idx = next((i for i, c in enumerate(col_names) if any(k in c for k in ['nome', 'razao', 'empresa'])), None)
                cnpj_idx = next((i for i, c in enumerate(col_names) if 'cnpj' in c), None)
                logo_idx = next((i for i, c in enumerate(col_names) if 'logo' in c), None)
                if name_idx is not None:
                    for row in rows:
                        if str(row[name_idx]).strip().lower() == str(empresa_nome).strip().lower():
                            if cnpj_idx is not None and row[cnpj_idx]:
                                cnpj = str(row[cnpj_idx]).strip()
                            if logo_idx is not None and row[logo_idx]:
                                logo_b64 = str(row[logo_idx]).strip()
                            break
                if cnpj != "Não informado" or logo_b64:
                    break
            except Exception:
                continue
    except Exception:
        pass
    finally:
        conn.close()
    return cnpj, logo_b64


import os

def _carregar_df_extintores_relatorio(DB_NAME, conn, empresa_filtro, is_admin, emp_usuario):
    try:
        init_extintores_db(DB_NAME)

        if not st.session_state.get("_limpou_extintor_id_1", False):
            conn_limpeza = sqlite3.connect(DB_NAME, timeout=10.0)
            try:
                cur_limpeza = conn_limpeza.cursor()
                cur_limpeza.execute("DELETE FROM extintores WHERE id = ?", (1,))
                conn_limpeza.commit()
            finally:
                conn_limpeza.close()
            st.session_state["_limpou_extintor_id_1"] = True

        nome_alvo = ""
        if is_admin and empresa_filtro and empresa_filtro != "Todas as Empresas":
            nome_alvo = " ".join(str(empresa_filtro).strip().lower().split())
        elif not is_admin and emp_usuario and str(emp_usuario).strip().lower() != "todas":
            nome_alvo = " ".join(str(emp_usuario).strip().lower().split())

        conn_emp = sqlite3.connect(DB_NAME, timeout=10.0)
        try:
            df_todos = pd.read_sql("SELECT * FROM extintores", conn_emp)
        finally:
            conn_emp.close()

        if df_todos is None or df_todos.empty:
            return pd.DataFrame()

        if nome_alvo and "empresa_id" in df_todos.columns:
            emp_norm = (
                df_todos["empresa_id"]
                .fillna("")
                .astype(str)
                .str.strip()
                .str.lower()
                .apply(lambda s: " ".join(s.split()))
            )
            df_empresa = df_todos[emp_norm == nome_alvo].copy()
            df_todas = df_todos[emp_norm == "todas"].copy()

            if not df_empresa.empty and not df_todas.empty:
                def _chave_extintor(df_sub):
                    return list(
                        zip(
                            df_sub.get("id", pd.Series(dtype=str)).fillna("").astype(str).str.strip(),
                            df_sub.get("num", pd.Series(dtype=str)).fillna("").astype(str).str.strip(),
                            df_sub.get("local_extintor", pd.Series(dtype=str)).fillna("").astype(str).str.strip().str.lower(),
                            df_sub.get("tipo_extintor", pd.Series(dtype=str)).fillna("").astype(str).str.strip().str.lower(),
                            df_sub.get("carga", pd.Series(dtype=str)).fillna("").astype(str).str.strip().str.lower(),
                        )
                    )

                chaves_emp = set(_chave_extintor(df_empresa))
                chaves_todas = _chave_extintor(df_todas)
                df_todas = df_todas[[ch not in chaves_emp for ch in chaves_todas]]
                df_ext = pd.concat([df_empresa, df_todas], ignore_index=True)
            elif not df_empresa.empty:
                df_ext = df_empresa
            else:
                df_ext = df_todas
        else:
            df_ext = df_todos

    except Exception:
        return pd.DataFrame()

    if df_ext is None or df_ext.empty:
        return pd.DataFrame()

    if "num" in df_ext.columns:
        df_ext = df_ext.sort_values(
            by=["num", "id"] if "id" in df_ext.columns else ["num"],
            ascending=True,
        )

    linhas = []
    for _, row in df_ext.iterrows():
        prox_rec = "" if pd.isna(row.get("proxima_recarga")) else str(row.get("proxima_recarga") or "").strip()
        prox_th = "" if pd.isna(row.get("data_proximo_teste_hidrostatico")) else str(row.get("data_proximo_teste_hidrostatico") or "").strip()
        st_rec = formatar_indicador_status(calcular_status_recarga(prox_rec))
        st_th = formatar_indicador_status(calcular_status_teste_hidrostatico(prox_th))

        linhas.append({
            "NÚM": row.get("num"),
            "LOCAL DO EXTINTOR": "" if pd.isna(row.get("local_extintor")) else str(row.get("local_extintor") or ""),
            "TIPO DE EXTINTOR/MANGUEIRAS": "" if pd.isna(row.get("tipo_extintor")) else str(row.get("tipo_extintor") or ""),
            "CARGA": padronizar_carga("" if pd.isna(row.get("carga")) else str(row.get("carga") or "")),
            "DATA DA RECARGA": "" if pd.isna(row.get("data_recarga")) else str(row.get("data_recarga") or ""),
            "VALIDADE DA RECARGA": st_rec,
            "PRÓXIMA RECARGA": prox_rec,
            "DATA DO ÚLTIMO TESTE HIDROSTÁTICO": "" if pd.isna(row.get("data_ultimo_teste_hidrostatico")) else str(row.get("data_ultimo_teste_hidrostatico") or ""),
            "STATUS DO TESTE HIDROSTÁTICO": st_th,
            "DATA DO PRÓXIMO TESTE HIDROSTÁTICO": prox_th,
            "OBSERVAÇÕES": "" if pd.isna(row.get("observacoes")) else str(row.get("observacoes") or ""),
        })

    return pd.DataFrame(linhas)


def renderizar_aba_relatorios(DB_NAME, is_admin, emp_usuario, get_empresas_func, formatar_colunas_func, adicionar_numeracao_func):
    st.markdown("""
        <style>
        .print-header { display: none; }
        .tabela-container { width: 100%; overflow-x: auto; margin-bottom: 20px; }
        .tabela-relatorio { width: 100%; border-collapse: collapse; font-family: Arial, sans-serif; font-size: 11px; background-color: #ffffff; }
        .tabela-relatorio th { background-color: #e9ecef; color: #000000 !important; font-weight: bold; border: 1px solid #444444; padding: 8px; text-align: left; }
        .tabela-relatorio td { color: #000000 !important; border: 1px solid #bbbbbb; padding: 6px; }
        .tabela-relatorio tr:nth-child(even) { background-color: #f8f9fa; }

        div.stButton > button {
            height: 38px !important;
            padding-top: 0px !important;
            padding-bottom: 0px !important;
            margin-top: 0px !important;
        }

        @media print {
            @page { size: A4 landscape; margin: 5mm; }

            section[data-testid="stSidebar"],
            div[data-testid="stSidebar"],
            header,
            footer,
            [data-testid="stHeader"],
            [data-testid="stToolbar"],
            [data-testid="stDecoration"],
            [data-testid="stDivider"],
            hr,
            .stButton,
            .stDownloadButton,
            div[data-testid="stDownloadButton"],
            .stCheckbox,
            .stSelectbox,
            .stAlert,
            iframe,
            div[data-testid="stIFrame"],
            div[data-testid="stImage"],
            .print-hide,
            .no-print,
            label {
                display: none !important;
                visibility: hidden !important;
                height: 0 !important;
                width: 0 !important;
                max-height: 0 !important;
                overflow: hidden !important;
                margin: 0 !important;
                padding: 0 !important;
                border: none !important;
            }

            body > * h1,
            [data-testid="stMain"] > div > div > h1 {
                display: none !important;
            }

            body, html, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
                background-color: #ffffff !important;
                color: #000000 !important;
                width: 100% !important;
                height: auto !important;
                min-height: 0 !important;
                margin: 0 !important;
                padding: 0 !important;
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
            }

            [data-testid="stMainBlockContainer"],
            .block-container {
                margin-top: 0 !important;
                margin-bottom: 0 !important;
                padding-top: 0 !important;
                padding-bottom: 0 !important;
                min-height: 0 !important;
            }

            [data-testid="stVerticalBlock"],
            [data-testid="stHorizontalBlock"],
            [data-testid="stElementContainer"],
            .element-container,
            .stMarkdown {
                gap: 0 !important;
                margin-top: 0 !important;
                margin-bottom: 0 !important;
                padding-top: 0 !important;
                padding-bottom: 0 !important;
                min-height: 0 !important;
            }

            [data-testid="stElementContainer"]:empty,
            .element-container:empty,
            .stMarkdown:empty,
            div:empty {
                display: none !important;
                height: 0 !important;
                margin: 0 !important;
                padding: 0 !important;
            }

            .print-header {
                display: block !important;
                margin-top: 0 !important;
                margin-bottom: 6px !important;
                padding-top: 0 !important;
                font-family: Arial, sans-serif !important;
                color: #000000 !important;
            }
            .print-header h1,
            .print-header h2,
            .print-header p {
                color: #000000 !important;
                margin-top: 0 !important;
                margin-bottom: 2px !important;
            }
            .print-header hr {
                display: block !important;
                visibility: visible !important;
                height: 1px !important;
                margin: 6px 0 8px 0 !important;
                border: 0 !important;
                border-top: 1px solid #000000 !important;
            }

            .tabela-container {
                overflow: visible !important;
                width: 100% !important;
                height: auto !important;
                display: block !important;
                margin-bottom: 0 !important;
                padding-bottom: 0 !important;
            }
            .tabela-relatorio {
                width: 100% !important;
                font-size: 9.5px !important;
                line-height: 1.2 !important;
                background-color: #ffffff !important;
                page-break-after: auto !important;
                break-after: auto !important;
            }
            .tabela-relatorio tr {
                page-break-inside: avoid !important;
                break-inside: avoid !important;
            }
            .tabela-relatorio th {
                background-color: #cccccc !important;
                color: #000000 !important;
                font-weight: bold !important;
                border: 1px solid #000000 !important;
                padding: 4px 5px !important;
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
            }
            .tabela-relatorio td {
                color: #000000 !important;
                background-color: #ffffff !important;
                border: 1px solid #000000 !important;
                padding: 3px 5px !important;
                font-weight: 500 !important;
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
            }
        }
        </style>
    """, unsafe_allow_html=True)

    col_h1, col_h2, col_h3 = st.columns([0.5, 0.25, 0.25])
    with col_h1: st.title("📈 Relatórios Consolidados")
    with col_h2:
        components.html("""
            <div style="font-family: Source Sans Pro, sans-serif; margin: 0; padding-top: 5px;">
                <button onclick="parent.window.print();" style="
                    display: inline-flex; align-items: center; justify-content: center;
                    background-color: rgb(255, 255, 255); color: rgb(49, 51, 63);
                    border: 1px solid rgb(230, 234, 241); padding: 0px 0.75rem;
                    border-radius: 0.5rem; font-weight: 400; font-size: 14px;
                    cursor: pointer; width: 100%; height: 38px; font-family: inherit;
                    box-shadow: rgba(0, 0, 0, 0.05) 0px 1px 2px 0px;
                ">
                    🖨️ Imprimir Relatórios
                </button>
            </div>
        """, height=44)
    with col_h3:
        st.markdown("<div style='height: 5px;'></div>", unsafe_allow_html=True)
        if st.button("🔄 Atualizar Aba", key="btn_atualizar_rel", use_container_width=True): st.rerun()

    st.markdown('<p style="font-weight: bold; margin-bottom: 5px;" class="print-hide">Selecione os relatórios que deseja visualizar:</p>', unsafe_allow_html=True)
    c_chk1, c_chk2, c_chk3, c_chk4 = st.columns(4)
    show_funcs = c_chk1.checkbox("Funcionários", value=False, key="chk_rel_funcs")
    show_ex = c_chk1.checkbox("Exames", value=False, key="chk_rel_exames")
    show_tr = c_chk2.checkbox("Treinamentos", value=False, key="chk_rel_trein")
    show_epi = c_chk2.checkbox("EPIs", value=False, key="chk_rel_epis")
    show_doc = c_chk3.checkbox("Documentos", value=False, key="chk_rel_docs")
    show_serv = c_chk3.checkbox("Serviços", value=False, key="chk_rel_serv")
    show_ext = c_chk3.checkbox("Extintores e Mangueiras", value=False, key="chk_rel_ext")
    show_abs = c_chk4.checkbox("Absenteísmo", value=False, key="chk_rel_abs")
    show_aniv = c_chk4.checkbox("🎂 Aniversariantes do Mês", value=False, key="chk_rel_aniv")

    empresa_global = str(st.session_state.get("empresa_global", "")).strip()
    emp_global_ativa = empresa_global if empresa_global and empresa_global != "Todas" else ""

    if is_admin:
        empresa_filtro = emp_global_ativa if emp_global_ativa else "Todas as Empresas"
        st.markdown(
            f'<div class="print-hide" style="font-size: 0.85rem; color: #666; margin-top: -8px; margin-bottom: 8px;">🏢 Relatório exibindo: <strong>{empresa_filtro}</strong> (definido em Empresa Ativa Global)</div>',
            unsafe_allow_html=True
        )
    else:
        empresa_filtro = emp_usuario

    st.markdown("---")

    cnpj_empresa_atual, logo_empresa_b64 = obter_dados_empresa_relatorio(DB_NAME, empresa_filtro)
    if logo_empresa_b64:
        src_logo_rel = logo_empresa_b64 if logo_empresa_b64.startswith("data:") else f"data:image/png;base64,{logo_empresa_b64}"
        logo_rel_html = f'<img src="{src_logo_rel}" style="max-height: 60px; max-width: 170px; object-fit: contain;" />'
    else:
        logo_rel_html = ""

    st.markdown(f"""
        <div class="print-header">
            <div style="display: flex; align-items: center; justify-content: space-between; gap: 16px;">
                <div>
                    <h2 style="margin:0; font-size:18pt; color:#000000;">Cassilab - Gestão em SST</h2>
                    <p style="margin:6px 0 2px 0; font-size:12pt; color:#000000;"><b>Empresa:</b> {empresa_filtro}</p>
                    <p style="margin:0; font-size:12pt; color:#000000;"><b>CNPJ:</b> {cnpj_empresa_atual}</p>
                </div>
                <div>{logo_rel_html}</div>
            </div>
            <hr style="border: 1px solid #000000; margin-top: 12px; margin-bottom: 20px;"/>
        </div>
    """, unsafe_allow_html=True)

    conn = sqlite3.connect(DB_NAME, timeout=10.0)
    try:
        df_funcs = pd.read_sql("SELECT * FROM base_funcionarios", conn)
        df_exames = pd.read_sql("SELECT * FROM exames", conn)
        df_trein = pd.read_sql("SELECT * FROM treinamentos", conn)
        df_epis = pd.read_sql("SELECT * FROM epis", conn)
        df_docs = pd.read_sql("SELECT * FROM documentos", conn)
        df_serv = pd.read_sql("SELECT * FROM servicos_realizados", conn)
        df_abs = pd.read_sql("SELECT * FROM absenteismo", conn)
    except Exception:
        df_funcs, df_exames, df_trein, df_epis, df_docs, df_serv, df_abs = (
            pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(),
            pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        )
    finally:
        conn.close()

    df_ext_rel = _carregar_df_extintores_relatorio(DB_NAME, None, empresa_filtro, is_admin, emp_usuario)

    # Filtragem por empresa
    if is_admin and empresa_filtro != "Todas as Empresas":
        emp_lower = str(empresa_filtro).strip().lower()
        if not df_funcs.empty and "empresa" in df_funcs.columns: df_funcs = df_funcs[df_funcs["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_exames.empty and "empresa" in df_exames.columns: df_exames = df_exames[df_exames["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_trein.empty and "empresa" in df_trein.columns: df_trein = df_trein[df_trein["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_epis.empty and "empresa" in df_epis.columns: df_epis = df_epis[df_epis["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_docs.empty and "empresa" in df_docs.columns: df_docs = df_docs[df_docs["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_serv.empty and "empresa" in df_serv.columns: df_serv = df_serv[df_serv["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_abs.empty and "empresa" in df_abs.columns: df_abs = df_abs[df_abs["empresa"].astype(str).str.strip().str.lower() == emp_lower]
    elif not is_admin:
        emp_lower = str(emp_usuario).strip().lower()
        if not df_funcs.empty and "empresa" in df_funcs.columns: df_funcs = df_funcs[df_funcs["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_exames.empty and "empresa" in df_exames.columns: df_exames = df_exames[df_exames["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_trein.empty and "empresa" in df_trein.columns: df_trein = df_trein[df_trein["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_epis.empty and "empresa" in df_epis.columns: df_epis = df_epis[df_epis["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_docs.empty and "empresa" in df_docs.columns: df_docs = df_docs[df_docs["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_serv.empty and "empresa" in df_serv.columns: df_serv = df_serv[df_serv["empresa"].astype(str).str.strip().str.lower() == emp_lower]
        if not df_abs.empty and "empresa" in df_abs.columns: df_abs = df_abs[df_abs["empresa"].astype(str).str.strip().str.lower() == emp_lower]

    # Ordenação alfabética
    if not df_funcs.empty and "funcionario" in df_funcs.columns: df_funcs = df_funcs.sort_values(by="funcionario", ascending=True)
    if not df_exames.empty and "funcionario" in df_exames.columns: df_exames = df_exames.sort_values(by="funcionario", ascending=True)
    if not df_trein.empty and "funcionario" in df_trein.columns: df_trein = df_trein.sort_values(by="funcionario", ascending=True)
    if not df_epis.empty and "funcionario" in df_epis.columns: df_epis = df_epis.sort_values(by="funcionario", ascending=True)
    if not df_docs.empty and "documento" in df_docs.columns: df_docs = df_docs.sort_values(by="documento", ascending=True)
    if not df_serv.empty and "servico" in df_serv.columns: df_serv = df_serv.sort_values(by="servico", ascending=True)
    if not df_abs.empty and "nome" in df_abs.columns: df_abs = df_abs.sort_values(by="nome", ascending=True)

    # Preparar dados de aniversariantes estritamente do MÊS CORRENTE
    df_aniversariantes = pd.DataFrame()
    if not df_funcs.empty and "data_nascimento" in df_funcs.columns:
        mes_atual = datetime.now().month
        lista_aniv = []
        for _, row in df_funcs.iterrows():
            dt_nasc = str(row.get("data_nascimento", "")).strip()
            if dt_nasc and dt_nasc not in ("nan", "None", ""):
                try:
                    partes = dt_nasc.split("/")
                    if len(partes) >= 2:
                        dia = int(partes[0])
                        mes = int(partes[1])
                        if mes == mes_atual:
                            lista_aniv.append({
                                "empresa": row.get("empresa", ""),
                                "funcionario": row.get("funcionario", ""),
                                "cargo": row.get("cargo", ""),
                                "data": dt_nasc,
                                "_dia": dia
                            })
                except Exception:
                    continue
        if lista_aniv:
            df_aniversariantes = pd.DataFrame(lista_aniv)
            df_aniversariantes = df_aniversariantes.sort_values(by=["_dia"]).drop(columns=["_dia"])

    def renderizar_tabela_html(df, titulo, csv_nome, formatar=True):
        st.subheader(titulo)
        if not df.empty:
            df_fmt = formatar_colunas_func(df) if formatar else df
            df_view = adicionar_numeracao_func_local(df_fmt)
            html_tabela = df_view.to_html(classes='tabela-relatorio', index=False, escape=False)
            st.markdown(f'<div class="tabela-container">{html_tabela}</div>', unsafe_allow_html=True)
            csv_data = df_view.to_csv(index=False).encode('utf-8')
            st.download_button(f"📥 Baixar {titulo} (CSV)", data=csv_data, file_name=csv_nome, mime="text/csv", key=f"dl_{csv_nome}")
        else:
            st.info(f"Nenhum registro encontrado para {titulo.lower()}.")
        st.markdown("---")

    def renderizar_aniversariantes_estilo(df):
        st.subheader("🎂 Aniversariantes do Mês")
        if not df.empty:
            empresas_unicas = df["empresa"].unique()
            for emp in empresas_unicas:
                st.markdown(f"#### 🏢 {emp}")
                funcs_emp = df[df["empresa"] == emp]
                for _, f in funcs_emp.iterrows():
                    cargo_txt = f" — *{f['cargo']}*" if f["cargo"] else ""
                    st.markdown(f"* **{f['data'][:5]}** — **{f['funcionario']}**{cargo_txt}")
                st.markdown("")
            
            csv_data = df.to_csv(index=False).encode('utf-8')
            st.download_button("📥 Baixar Relatório de Aniversariantes (CSV)", data=csv_data, file_name="relatorio_aniversariantes_mes.csv", mime="text/csv", key="dl_aniv_mes")
        else:
            st.info("Nenhum aniversariante registrado para este mês.")
        st.markdown("---")

    if show_funcs: renderizar_tabela_html(df_funcs, "👥 Relatório de Funcionários", "relatorio_funcionarios.csv")
    if show_ex: renderizar_tabela_html(df_exames, "🩺 Relatório de Exames Ocupacionais", "relatorio_exames.csv")
    if show_tr: renderizar_tabela_html(df_trein, "📚 Relatório de Treinamentos", "relatorio_treinamentos.csv")
    if show_epi: renderizar_tabela_html(df_epis, "🦺 Relatório de EPIs", "relatorio_epis.csv")
    if show_doc: renderizar_tabela_html(df_docs, "📄 Relatório de Documentos", "relatorio_documentos.csv")
    if show_serv: renderizar_tabela_html(df_serv, "🛠️ Relatório de Serviços Realizados", "relatorio_servicos.csv")
    if show_ext: renderizar_tabela_html(df_ext_rel, "🧯 Relatório de Extintores e Mangueiras", "relatorio_extintores_mangueiras.csv", formatar=False)
    if show_abs: renderizar_tabela_html(df_abs, "📊 Relatório de Absenteísmo", "relatorio_absenteismo.csv")
    if show_aniv: renderizar_aniversariantes_estilo(df_aniversariantes)


def adicionar_numeracao_func_local(df):
    if df is None or df.empty: return df
    df = df.copy()
    if "Nº" in df.columns: df = df.drop(columns=["Nº"])
    df.insert(0, "Nº", range(1, len(df) + 1))
    return df

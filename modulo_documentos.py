from datetime import datetime
import pandas as pd
import sqlite3
import streamlit as st
import streamlit.components.v1 as components


def renderizar_aba_documentos(
    DB_NAME,
    is_admin,
    emp_usuario,
    pode_lancar,
    pode_editar,
    pode_excluir,
    get_empresas_func,
    calcular_proxima_renovacao_func,
    calcular_status_por_data_func,
    validar_e_formatar_data_input_func,
    sincronizar_status_documentos_func,
    atualizar_filtro_empresa_func,
    registrar_log_func,
    formatar_data_br_func,
    formatar_status_visual_func,
    formatar_titulo_func,
    formatar_colunas_func,
    adicionar_numeracao_func,
    reset_doc_selection_func,
    dialog_editar_documento_func,
):
    col_h1, col_h2 = st.columns([0.8, 0.2])
    with col_h1:
        st.title("📄 Controle de Documentos da Empresa")
    with col_h2:
        st.write("")
        if st.button("🔄 Atualizar Aba", key="btn_atualizar_doc"):
            st.rerun()

    empresas = get_empresas_func()
    empresa_global = str(st.session_state.get("empresa_global", "")).strip()
    emp_global_ativa = empresa_global if empresa_global and empresa_global != "Todas" else ""

    if pode_lancar:
        with st.expander("➕ Adicionar Novo Documento", expanded=False):
            if is_admin:
                empresa_sel = emp_global_ativa
                if empresa_sel:
                    st.caption(f"🏢 Empresa ativa selecionada no menu: **{empresa_sel}**")
                else:
                    st.warning("⚠️ Selecione uma empresa específica em **🏢 Empresa Ativa (Global)** no menu lateral para cadastrar documento.")
            else:
                empresa_sel = emp_usuario
            conn = sqlite3.connect(DB_NAME, timeout=10.0)
            df_cad_serv_doc = pd.read_sql(
                "SELECT servico FROM cad_servicos ORDER BY servico ASC", conn
            )
            conn.close()
            lista_servicos_doc = (
                df_cad_serv_doc["servico"].tolist()
                if not df_cad_serv_doc.empty
                else []
            )
            with st.form("form_documento"):
                c1, c2 = st.columns(2)
                if lista_servicos_doc:
                    nome_doc = c1.selectbox("Nome do Documento / Serviço", lista_servicos_doc)
                else:
                    nome_doc = c1.text_input("Nome do Documento (ex: PGR, PCMSO, LTCAT)")
                dt_emissao = c2.text_input(
                    "Data de Emissão", value=datetime.today().strftime("%d/%m/%Y")
                )
                vigencia_doc = c1.text_input(
                    "Vigência (ex: 1 ano, 2 anos, 6 meses)", value="1 ano"
                )
                proximo_calc = calcular_proxima_renovacao_func(dt_emissao, vigencia_doc)
                proxima_renovacao_input = c2.text_input(
                    "Data da Próxima Renovação/Atualização", value=proximo_calc
                )

                status_calc_form = calcular_status_por_data_func(
                    proxima_renovacao_input if proxima_renovacao_input else proximo_calc
                )
                st.info(f"Status calculado automaticamente: **{status_calc_form}**")

                if st.form_submit_button("Salvar Documento"):
                    if not empresa_sel:
                        st.error("Selecione uma empresa específica em **🏢 Empresa Ativa (Global)** no menu lateral.")
                    elif nome_doc and str(nome_doc).strip():
                        proxima_renovacao_final = (
                            calcular_proxima_renovacao_func(dt_emissao, vigencia_doc)
                            if not proxima_renovacao_input
                            else validar_e_formatar_data_input_func(proxima_renovacao_input)
                        )
                        status_final_form = calcular_status_por_data_func(
                            proxima_renovacao_final
                        )

                        conn = sqlite3.connect(DB_NAME, timeout=10.0)
                        doc_fmt = formatar_titulo_func(nome_doc)
                        conn.execute(
                            """INSERT INTO documentos (empresa, documento, data_emissao, vigencia, proxima_renovacao, status) VALUES (?,?,?,?,?,?)""",
                            (
                                empresa_sel,
                                doc_fmt,
                                validar_e_formatar_data_input_func(dt_emissao),
                                vigencia_doc.strip(),
                                proxima_renovacao_final,
                                status_final_form,
                            ),
                        )
                        conn.commit()
                        conn.close()
                        sincronizar_status_documentos_func()
                        if "editor_selecao_documentos" in st.session_state:
                            del st.session_state["editor_selecao_documentos"]
                        st.session_state["sel_id_doc"] = None

                        atualizar_filtro_empresa_func(empresa_sel)

                        st.session_state["msg_sucesso"] = "✅ Operação salva com sucesso!"
                        registrar_log_func(
                            st.session_state.get("nome_usuario", "Desconhecido"),
                            empresa_sel,
                            f"Cadastrou documento: {doc_fmt}",
                        )
                        st.rerun()
                    else:
                        st.error("Preencha o nome do documento.")

    st.subheader("Documentos Cadastrados")
    if is_admin:
        filtro_doc = emp_global_ativa if emp_global_ativa else "Todas as Empresas"
        st.caption(f"🏢 Visualizando: **{filtro_doc}** (definido em Empresa Ativa Global)")
    else:
        filtro_doc = emp_usuario
    conn = sqlite3.connect(DB_NAME, timeout=10.0)
    df_doc = pd.read_sql("SELECT * FROM documentos ORDER BY documento ASC", conn)
    conn.close()

    if is_admin and filtro_doc != "Todas as Empresas" and not df_doc.empty:
        df_doc = df_doc[
            df_doc["empresa"].astype(str).str.strip().str.lower()
            == str(filtro_doc).strip().lower()
        ]
    elif not is_admin and not df_doc.empty:
        df_doc = df_doc[
            df_doc["empresa"].astype(str).str.strip().str.lower()
            == str(emp_usuario).strip().lower()
        ]

    if not df_doc.empty:
        df_doc["data_emissao"] = df_doc["data_emissao"].apply(formatar_data_br_func)
        df_doc["proxima_renovacao"] = df_doc["proxima_renovacao"].apply(
            formatar_data_br_func
        )
        df_doc["status"] = df_doc["status"].apply(
            lambda x: formatar_status_visual_func(x, "doc")
        )
        df_doc["_id_banco"] = df_doc["id"]

        if is_admin or pode_editar:
            if "sel_id_doc" not in st.session_state:
                st.session_state["sel_id_doc"] = None

            df_doc["Selecionar"] = df_doc["_id_banco"] == st.session_state["sel_id_doc"]
            cols_doc_ord = [
                "Selecionar",
                "_id_banco",
                "empresa",
                "documento",
                "data_emissao",
                "vigencia",
                "proxima_renovacao",
                "status",
            ]
            df_doc_sel = df_doc[[c for c in cols_doc_ord if c in df_doc.columns]]
            df_doc_exib = formatar_colunas_func(df_doc_sel)
            df_doc_exib = adicionar_numeracao_func(df_doc_exib)

            editado_doc = st.data_editor(
                df_doc_exib,
                hide_index=True,
                num_rows="fixed",
                key="editor_selecao_documentos",
                use_container_width=True,
                column_config={
                    "Selecionar": st.column_config.CheckboxColumn(
                        "Selecionar", required=True
                    ),
                    "_id_banco": None,
                    "Nº": st.column_config.NumberColumn("Nº", disabled=True),
                },
            )

            col_sel_nome = "Selecionar" if "Selecionar" in editado_doc.columns else editado_doc.columns[0]

            linhas_marcadas = editado_doc[editado_doc[col_sel_nome] == True][
                "_id_banco"
            ].tolist() if "_id_banco" in editado_doc.columns else []

            if linhas_marcadas:
                st.session_state["sel_id_doc"] = int(linhas_marcadas[-1])
            else:
                st.session_state["sel_id_doc"] = None

            st.write("")
            col_doc_b1, col_doc_b2 = st.columns(2)

            if pode_excluir:
                if col_doc_b2.button(
                    "🗑️ Excluir Documento Selecionado",
                    key="btn_excluir_doc",
                    use_container_width=True,
                ):
                    if st.session_state["sel_id_doc"] is not None:
                        id_exc_doc = int(st.session_state["sel_id_doc"])
                        conn_exc = sqlite3.connect(DB_NAME, timeout=10.0)
                        cursor_exc = conn_exc.cursor()
                        cursor_exc.execute(
                            "SELECT documento FROM documentos WHERE id = ?", (id_exc_doc,)
                        )
                        reg_exc_doc = cursor_exc.fetchone()
                        cursor_exc.execute("DELETE FROM documentos WHERE id = ?", (id_exc_doc,))
                        conn_exc.commit()
                        conn_exc.close()

                        st.session_state["sel_id_doc"] = None
                        if "editor_selecao_documentos" in st.session_state:
                            del st.session_state["editor_selecao_documentos"]
                        st.session_state["msg_sucesso"] = "🗑️ Documento excluído com sucesso!"
                        registrar_log_func(
                            st.session_state.get("nome_usuario", "Desconhecido"),
                            filtro_doc if filtro_doc != "Todas as Empresas" else "Geral",
                            f"Excluiu documento ({reg_exc_doc[0] if reg_exc_doc else ''})",
                        )
                        st.rerun()
                    else:
                        st.warning("⚠️ Selecione um documento marcando o quadradinho.")

            if pode_editar:
                if col_doc_b1.button(
                    "✏️ Editar Documento Selecionado",
                    key="btn_editar_doc_modal",
                    use_container_width=True,
                ):
                    if st.session_state["sel_id_doc"] is not None:
                        st.session_state["modal_edit_doc_id"] = int(
                            st.session_state["sel_id_doc"]
                        )
                        st.rerun()
                    else:
                        st.warning("⚠️ Selecione um documento marcando o quadradinho para editar.")

            if st.session_state.get("modal_edit_doc_id"):
                id_ed_doc = st.session_state["modal_edit_doc_id"]
                if callable(dialog_editar_documento_func):
                    dialog_editar_documento_func(id_ed_doc)
        else:
            df_doc_exib = df_doc[[
                "empresa",
                "documento",
                "data_emissao",
                "vigencia",
                "proxima_renovacao",
                "status",
            ]]
            df_doc_exib = adicionar_numeracao_func(df_doc_exib)
            st.dataframe(
                formatar_colunas_func(df_doc_exib),
                use_container_width=True,
                hide_index=True,
            )
    else:
        st.info("ℹ️ Nenhum documento cadastrado.")


def _formatar_data_extenso_ptbr(dt_obj):
    meses = {
        1: "janeiro",
        2: "fevereiro",
        3: "março",
        4: "abril",
        5: "maio",
        6: "junho",
        7: "julho",
        8: "agosto",
        9: "setembro",
        10: "outubro",
        11: "novembro",
        12: "dezembro",
    }
    return f"{dt_obj.day:02d} de {meses.get(dt_obj.month, '')} de {dt_obj.year}"


def gerar_html_termo_adesao(empresa, nome, matricula, cargo, setor, cpf, cnpj="", local=""):
    empresa_limpa = empresa or "Empresa"
    nome_limpo = nome or ""
    cnpj_limpo = cnpj or "____________________________________________________"
    cpf_limpo = cpf or "___________________________"
    cargo_limpo = cargo or "___________________________"
    local_limpo = (str(local or "").strip()) or (str(empresa or "").strip()) or "Local não informado"
    data_hoje_extenso = _formatar_data_extenso_ptbr(datetime.now())
    mat_str = str(matricula or "").strip()
    setor_str = str(setor or "").strip()
    extra_info = (
        f"<br><b>MATRÍCULA:</b> {mat_str} &nbsp;|&nbsp; <b>SETOR:</b> {setor_str or '—'}"
        if (mat_str or setor_str)
        else ""
    )

    html_content = f"""
    <!DOCTYPE html>
    <html lang="pt-BR">
    <head>
        <meta charset="UTF-8">
        <title>Termo de Adesão - {nome_limpo}</title>
        <style>
            @page {{ size: A4 portrait; margin: 15mm; }}
            body {{ font-family: Arial, sans-serif; font-size: 11.5px; color: #111; line-height: 1.5; margin: 20px; }}
            h2 {{ text-align: center; font-size: 13.5px; margin-bottom: 14px; text-transform: uppercase; border-bottom: 2px solid #000; padding-bottom: 6px; }}
            .box-dados {{ border: 1px solid #444; padding: 10px 12px; margin-bottom: 14px; background: #fafafa; font-size: 11px; line-height: 1.65; }}
            .secao-titulo {{ font-weight: bold; margin-top: 12px; margin-bottom: 4px; text-transform: uppercase; font-size: 11.5px; }}
            p {{ text-align: justify; margin: 6px 0; }}
            ul {{ margin: 6px 0 10px 20px; padding: 0; }}
            li {{ text-align: justify; margin-bottom: 4px; }}
            .local-data {{ margin-top: 22px; text-align: left; }}
            .assinatura {{ margin-top: 38px; text-align: center; }}
            .linha-ass {{ display: inline-block; width: 360px; border-top: 1px solid #000; padding-top: 4px; font-weight: bold; }}
        </style>
    </head>
    <body>
        <h2>TERMO DE ADESÃO AO REGISTRO ELETRÔNICO DE ENTREGA DE EPI E CIÊNCIA LGPD</h2>

        <div class="box-dados">
            <b>EMPRESA EMPREGADORA:</b> {empresa_limpa}<br>
            <b>CNPJ:</b> {cnpj_limpo}<br><br>
            <b>COLABORADOR(A):</b> {nome_limpo}<br>
            <b>CPF:</b> {cpf_limpo} &nbsp;|&nbsp;
            <b>CARGO/FUNÇÃO:</b> {cargo_limpo}
            {extra_info}
        </div>

        <div class="secao-titulo">1. OBJETO E VALIDADE JURÍDICA (NR-06 e Lei nº 14.063/2020)</div>
        <p>Pelo presente termo, o(a) COLABORADOR(A) acima identificado(a) adere formalmente ao sistema eletrônico de controle, entrega e devolução de Equipamentos de Proteção Individual (EPIs) utilizado pela EMPRESA, em conformidade com a Norma Regulamentadora nº 06 (NR-06) do Ministério do Trabalho e Emprego e com a Lei nº 14.063/2020 (Assinatura Eletrônica Avançada).</p>

        <div class="secao-titulo">2. MÉTODOS DE ASSINATURA ELETRÔNICA</div>
        <p>O(A) COLABORADOR(A) declara estar ciente e de acordo que cada retirada ou devolução de EPI será confirmada eletronicamente mediante:</p>
        <p style="margin-left: 14px;">
            <b>a)</b> Validação Biométrica (impressão digital vinculada ao seu cadastro); ou<br>
            <b>b)</b> Senha Pessoal Intransferível (PIN de 4 dígitos), utilizada como redundância em caso de indisponibilidade do leitor biométrico ou desgaste temporário da digital.
        </p>
        <p>O(A) COLABORADOR(A) compromete-se a manter seu PIN pessoal em sigilo absoluto, não o compartilhando com terceiros, colegas ou supervisores.</p>

        <div class="secao-titulo">3. PROTEÇÃO DE DADOS PESSOAIS E BIOMETRIA (LGPD – Lei nº 13.709/2018)</div>
        <p>Em atendimento à Lei Geral de Proteção de Dados (art. 5º, II e art. 11, II, "a"), o(a) COLABORADOR(A) fica ciente de que:</p>
        <ul>
            <li>O sistema não armazena imagem da impressão digital, utilizando apenas código criptográfico (template/credencial) irreversível;</li>
            <li>Os dados coletados têm finalidade exclusiva de cumprir obrigação legal trabalhista e previdenciária (comprovação de fornecimento, uso e devolução de EPIs);</li>
            <li>As informações permanecerão armazenadas em ambiente protegido por criptografia e controle de acesso pelo prazo legal exigido pela legislação trabalhista e previdenciária.</li>
        </ul>

        <div class="local-data">
            <b>Local e Data:</b> {local_limpo}, {data_hoje_extenso}.
        </div>

        <div class="assinatura">
            <div class="linha-ass">{nome_limpo}<br><span style="font-weight:normal; font-size:10px;">Assinatura do(a) Colaborador(a)</span></div>
        </div>
    </body>
    </html>
    """
    return html_content


def renderizar_botao_imprimir_termo(empresa, nome, matricula, cargo, setor, cpf, cnpj="", local=""):
    html_termo = gerar_html_termo_adesao(
        empresa, nome, matricula, cargo, setor, cpf, cnpj=cnpj, local=local
    )

    botao_html = """
        <div class="no-print" style="text-align: right; margin-bottom: 14px;">
            <button onclick="window.print()" style="padding: 8px 16px; font-size: 13px; font-weight: bold; cursor: pointer; border-radius: 6px; border: 1px solid #222; background: #e8eef5; color: #111;">
                🖨️ Imprimir / Salvar PDF
            </button>
        </div>
        <style>
            @media print {
                .no-print { display: none !important; }
            }
        </style>
    """
    html_pronto = html_termo.replace("<body>", f"<body>{botao_html}", 1)
    html_b64 = base64.b64encode(html_pronto.encode("utf-8")).decode("ascii")
    data_uri = f"data:text/html;charset=utf-8;base64,{html_b64}"

    st.markdown("---")
    st.markdown("#### 📄 Documento Oficial")

    st.link_button(
        "🖨️ Abrir Termo em Nova Aba para Imprimir",
        url=data_uri,
        use_container_width=True,import base64
from datetime import datetime
from pathlib import Path
import pandas as pd
import sqlite3
import streamlit as st
import streamlit.components.v1 as components


def _formatar_data_extenso_ptbr(dt_obj):
    meses = {
        1: "janeiro",
        2: "fevereiro",
        3: "março",
        4: "abril",
        5: "maio",
        6: "junho",
        7: "julho",
        8: "agosto",
        9: "setembro",
        10: "outubro",
        11: "novembro",
        12: "dezembro",
    }
    return f"{dt_obj.day:02d} de {meses.get(dt_obj.month, '')} de {dt_obj.year}"


def _preparar_src_logo(logo_url):
    val = str(logo_url or "").strip()
    if not val:
        return ""
    if val.startswith(("http://", "https://", "data:image/")):
        return val
    try:
        p = Path(val)
        if p.exists() and p.is_file():
            ext = p.suffix.lower().lstrip(".")
            mime = "jpeg" if ext in ("jpg", "jpeg") else (ext or "png")
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            return f"data:image/{mime};base64,{b64}"
    except Exception:
        pass
    return ""


def renderizar_aba_documentos(
    DB_NAME,
    is_admin,
    emp_usuario,
    pode_lancar,
    pode_editar,
    pode_excluir,
    get_empresas_func,
    calcular_proxima_renovacao_func,
    calcular_status_por_data_func,
    validar_e_formatar_data_input_func,
    sincronizar_status_documentos_func,
    atualizar_filtro_empresa_func,
    registrar_log_func,
    formatar_data_br_func,
    formatar_status_visual_func,
    formatar_titulo_func,
    formatar_colunas_func,
    adicionar_numeracao_func,
    reset_doc_selection_func,
    dialog_editar_documento_func,
):
    col_h1, col_h2 = st.columns([0.8, 0.2])
    with col_h1:
        st.title("📄 Controle de Documentos da Empresa")
    with col_h2:
        st.write("")
        if st.button("🔄 Atualizar Aba", key="btn_atualizar_doc"):
            st.rerun()

    empresas = get_empresas_func()
    empresa_global = str(st.session_state.get("empresa_global", "")).strip()
    emp_global_ativa = empresa_global if empresa_global and empresa_global != "Todas" else ""

    if pode_lancar:
        with st.expander("➕ Adicionar Novo Documento", expanded=False):
            if is_admin:
                empresa_sel = emp_global_ativa
                if empresa_sel:
                    st.caption(f"🏢 Empresa ativa selecionada no menu: **{empresa_sel}**")
                else:
                    st.warning("⚠️ Selecione uma empresa específica em **🏢 Empresa Ativa (Global)** no menu lateral para cadastrar documento.")
            else:
                empresa_sel = emp_usuario
            conn = sqlite3.connect(DB_NAME, timeout=10.0)
            df_cad_serv_doc = pd.read_sql(
                "SELECT servico FROM cad_servicos ORDER BY servico ASC", conn
            )
            conn.close()
            lista_servicos_doc = (
                df_cad_serv_doc["servico"].tolist()
                if not df_cad_serv_doc.empty
                else []
            )
            with st.form("form_documento"):
                c1, c2 = st.columns(2)
                if lista_servicos_doc:
                    nome_doc = c1.selectbox("Nome do Documento / Serviço", lista_servicos_doc)
                else:
                    nome_doc = c1.text_input("Nome do Documento (ex: PGR, PCMSO, LTCAT)")
                dt_emissao = c2.text_input(
                    "Data de Emissão", value=datetime.today().strftime("%d/%m/%Y")
                )
                vigencia_doc = c1.text_input(
                    "Vigência (ex: 1 ano, 2 anos, 6 meses)", value="1 ano"
                )
                proximo_calc = calcular_proxima_renovacao_func(dt_emissao, vigencia_doc)
                proxima_renovacao_input = c2.text_input(
                    "Data da Próxima Renovação/Atualização", value=proximo_calc
                )

                status_calc_form = calcular_status_por_data_func(
                    proxima_renovacao_input if proxima_renovacao_input else proximo_calc
                )
                st.info(f"Status calculado automaticamente: **{status_calc_form}**")

                if st.form_submit_button("Salvar Documento"):
                    if not empresa_sel:
                        st.error("Selecione uma empresa específica em **🏢 Empresa Ativa (Global)** no menu lateral.")
                    elif nome_doc and str(nome_doc).strip():
                        proxima_renovacao_final = (
                            calcular_proxima_renovacao_func(dt_emissao, vigencia_doc)
                            if not proxima_renovacao_input
                            else validar_e_formatar_data_input_func(proxima_renovacao_input)
                        )
                        status_final_form = calcular_status_por_data_func(
                            proxima_renovacao_final
                        )

                        conn = sqlite3.connect(DB_NAME, timeout=10.0)
                        doc_fmt = formatar_titulo_func(nome_doc)
                        conn.execute(
                            """INSERT INTO documentos (empresa, documento, data_emissao, vigencia, proxima_renovacao, status) VALUES (?,?,?,?,?,?)""",
                            (
                                empresa_sel,
                                doc_fmt,
                                validar_e_formatar_data_input_func(dt_emissao),
                                vigencia_doc.strip(),
                                proxima_renovacao_final,
                                status_final_form,
                            ),
                        )
                        conn.commit()
                        conn.close()
                        sincronizar_status_documentos_func()
                        if "editor_selecao_documentos" in st.session_state:
                            del st.session_state["editor_selecao_documentos"]
                        st.session_state["sel_id_doc"] = None

                        atualizar_filtro_empresa_func(empresa_sel)

                        st.session_state["msg_sucesso"] = "✅ Operação salva com sucesso!"
                        registrar_log_func(
                            st.session_state.get("nome_usuario", "Desconhecido"),
                            empresa_sel,
                            f"Cadastrou documento: {doc_fmt}",
                        )
                        st.rerun()
                    else:
                        st.error("Preencha o nome do documento.")

    st.subheader("Documentos Cadastrados")
    if is_admin:
        filtro_doc = emp_global_ativa if emp_global_ativa else "Todas as Empresas"
        st.caption(f"🏢 Visualizando: **{filtro_doc}** (definido em Empresa Ativa Global)")
    else:
        filtro_doc = emp_usuario
    conn = sqlite3.connect(DB_NAME, timeout=10.0)
    df_doc = pd.read_sql("SELECT * FROM documentos ORDER BY documento ASC", conn)
    conn.close()

    if is_admin and filtro_doc != "Todas as Empresas" and not df_doc.empty:
        df_doc = df_doc[
            df_doc["empresa"].astype(str).str.strip().str.lower()
            == str(filtro_doc).strip().lower()
        ]
    elif not is_admin and not df_doc.empty:
        df_doc = df_doc[
            df_doc["empresa"].astype(str).str.strip().str.lower()
            == str(emp_usuario).strip().lower()
        ]

    if not df_doc.empty:
        df_doc["data_emissao"] = df_doc["data_emissao"].apply(formatar_data_br_func)
        df_doc["proxima_renovacao"] = df_doc["proxima_renovacao"].apply(
            formatar_data_br_func
        )
        df_doc["status"] = df_doc["status"].apply(
            lambda x: formatar_status_visual_func(x, "doc")
        )
        df_doc["_id_banco"] = df_doc["id"]

        if is_admin or pode_editar:
            if "sel_id_doc" not in st.session_state:
                st.session_state["sel_id_doc"] = None

            df_doc["Selecionar"] = df_doc["_id_banco"] == st.session_state["sel_id_doc"]
            cols_doc_ord = [
                "Selecionar",
                "_id_banco",
                "empresa",
                "documento",
                "data_emissao",
                "vigencia",
                "proxima_renovacao",
                "status",
            ]
            df_doc_sel = df_doc[[c for c in cols_doc_ord if c in df_doc.columns]]
            df_doc_exib = formatar_colunas_func(df_doc_sel)
            df_doc_exib = adicionar_numeracao_func(df_doc_exib)

            editado_doc = st.data_editor(
                df_doc_exib,
                hide_index=True,
                num_rows="fixed",
                key="editor_selecao_documentos",
                use_container_width=True,
                column_config={
                    "Selecionar": st.column_config.CheckboxColumn(
                        "Selecionar", required=True
                    ),
                    "_id_banco": None,
                    "Nº": st.column_config.NumberColumn("Nº", disabled=True),
                },
            )

            col_sel_nome = "Selecionar" if "Selecionar" in editado_doc.columns else editado_doc.columns[0]

            linhas_marcadas = editado_doc[editado_doc[col_sel_nome] == True][
                "_id_banco"
            ].tolist() if "_id_banco" in editado_doc.columns else []

            if linhas_marcadas:
                st.session_state["sel_id_doc"] = int(linhas_marcadas[-1])
            else:
                st.session_state["sel_id_doc"] = None

            st.write("")
            col_doc_b1, col_doc_b2 = st.columns(2)

            if pode_excluir:
                if col_doc_b2.button(
                    "🗑️ Excluir Documento Selecionado",
                    key="btn_excluir_doc",
                    use_container_width=True,
                ):
                    if st.session_state["sel_id_doc"] is not None:
                        id_exc_doc = int(st.session_state["sel_id_doc"])
                        conn_exc = sqlite3.connect(DB_NAME, timeout=10.0)
                        cursor_exc = conn_exc.cursor()
                        cursor_exc.execute(
                            "SELECT documento FROM documentos WHERE id = ?", (id_exc_doc,)
                        )
                        reg_exc_doc = cursor_exc.fetchone()
                        cursor_exc.execute("DELETE FROM documentos WHERE id = ?", (id_exc_doc,))
                        conn_exc.commit()
                        conn_exc.close()

                        st.session_state["sel_id_doc"] = None
                        if "editor_selecao_documentos" in st.session_state:
                            del st.session_state["editor_selecao_documentos"]
                        st.session_state["msg_sucesso"] = "🗑️ Documento excluído com sucesso!"
                        registrar_log_func(
                            st.session_state.get("nome_usuario", "Desconhecido"),
                            filtro_doc if filtro_doc != "Todas as Empresas" else "Geral",
                            f"Excluiu documento ({reg_exc_doc[0] if reg_exc_doc else ''})",
                        )
                        st.rerun()
                    else:
                        st.warning("⚠️ Selecione um documento marcando o quadradinho.")

            if pode_editar:
                if col_doc_b1.button(
                    "✏️ Editar Documento Selecionado",
                    key="btn_editar_doc_modal",
                    use_container_width=True,
                ):
                    if st.session_state["sel_id_doc"] is not None:
                        st.session_state["modal_edit_doc_id"] = int(
                            st.session_state["sel_id_doc"]
                        )
                        st.rerun()
                    else:
                        st.warning("⚠️ Selecione um documento marcando o quadradinho para editar.")

            if st.session_state.get("modal_edit_doc_id"):
                id_ed_doc = st.session_state["modal_edit_doc_id"]
                if callable(dialog_editar_documento_func):
                    dialog_editar_documento_func(id_ed_doc)
        else:
            df_doc_exib = df_doc[[
                "empresa",
                "documento",
                "data_emissao",
                "vigencia",
                "proxima_renovacao",
                "status",
            ]]
            df_doc_exib = adicionar_numeracao_func(df_doc_exib)
            st.dataframe(
                formatar_colunas_func(df_doc_exib),
                use_container_width=True,
                hide_index=True,
            )
    else:
        st.info("ℹ️ Nenhum documento cadastrado.")


def gerar_html_termo_adesao(
    empresa, nome, matricula, cargo, setor, cpf, cnpj="", local="", logo_url=""
):
    empresa_limpa = empresa or "Empresa"
    nome_limpo = nome or ""
    cnpj_limpo = cnpj or "____________________________________________________"
    cpf_limpo = cpf or "___________________________"
    cargo_limpo = cargo or "___________________________"
    local_limpo = (str(local or "").strip()) or (str(empresa or "").strip()) or "Local não informado"
    data_hoje_extenso = _formatar_data_extenso_ptbr(datetime.now())
    mat_str = str(matricula or "").strip()
    setor_str = str(setor or "").strip()
    extra_info = (
        f"<br><b>MATRÍCULA:</b> {mat_str} &nbsp;|&nbsp; <b>SETOR:</b> {setor_str or '—'}"
        if (mat_str or setor_str)
        else ""
    )

    logo_src = _preparar_src_logo(logo_url)
    logo_html = (
        f'<img src="{logo_src}" alt="Logo {empresa_limpa}" style="max-height: 48px; max-width: 150px; object-fit: contain;">'
        if logo_src
        else ""
    )

    html_content = f"""
    <!DOCTYPE html>
    <html lang="pt-BR">
    <head>
        <meta charset="UTF-8">
        <title>Termo de Adesão - {nome_limpo}</title>
        <style>
            @page {{ size: A4 portrait; margin: 10mm 12mm; }}
            body {{ font-family: Arial, sans-serif; font-size: 10.5px; color: #111; line-height: 1.38; margin: 10px 16px; }}
            .topo-doc {{ display: flex; align-items: center; justify-content: space-between; border-bottom: 2px solid #111; padding-bottom: 8px; margin-bottom: 10px; gap: 12px; }}
            .topo-titulo {{ flex: 1; text-align: center; }}
            h2 {{ margin: 0; font-size: 12.2px; text-transform: uppercase; letter-spacing: 0.3px; }}
            .subtitulo-doc {{ font-size: 9.5px; color: #444; margin-top: 2px; }}
            .box-dados {{ border: 1px solid #555; padding: 7px 10px; margin-bottom: 10px; background: #fafafa; font-size: 10.2px; line-height: 1.48; border-radius: 4px; }}
            .secao-titulo {{ font-weight: bold; margin-top: 8px; margin-bottom: 3px; text-transform: uppercase; font-size: 10.5px; }}
            p {{ text-align: justify; margin: 4px 0; }}
            ul {{ margin: 4px 0 8px 18px; padding: 0; }}
            li {{ text-align: justify; margin-bottom: 2.5px; }}
            .local-data {{ margin-top: 12px; text-align: left; font-size: 10.5px; }}
            .assinatura {{ margin-top: 24px; text-align: center; page-break-inside: avoid; }}
            .linha-ass {{ display: inline-block; width: 340px; border-top: 1px solid #000; padding-top: 4px; font-weight: bold; font-size: 10.5px; }}
        </style>
    </head>
    <body>
        <div class="topo-doc">
            <div>{logo_html}</div>
            <div class="topo-titulo">
                <h2>TERMO DE ADESÃO AO REGISTRO ELETRÔNICO DE ENTREGA DE EPI E CIÊNCIA LGPD</h2>
                <div class="subtitulo-doc">Controle de Equipamentos de Proteção Individual • NR-06 • Lei nº 14.063/2020 • LGPD</div>
            </div>
        </div>

        <div class="box-dados">
            <b>EMPRESA EMPREGADORA:</b> {empresa_limpa} &nbsp;|&nbsp; <b>CNPJ:</b> {cnpj_limpo}<br>
            <b>COLABORADOR(A):</b> {nome_limpo}<br>
            <b>CPF:</b> {cpf_limpo} &nbsp;|&nbsp; <b>CARGO/FUNÇÃO:</b> {cargo_limpo}
            {extra_info}
        </div>

        <div class="secao-titulo">1. OBJETO E VALIDADE JURÍDICA (NR-06 e Lei nº 14.063/2020)</div>
        <p>Pelo presente termo, o(a) COLABORADOR(A) acima identificado(a) adere formalmente ao sistema eletrônico de controle, entrega e devolução de Equipamentos de Proteção Individual (EPIs) utilizado pela EMPRESA, em conformidade com a Norma Regulamentadora nº 06 (NR-06) do Ministério do Trabalho e Emprego e com a Lei nº 14.063/2020 (Assinatura Eletrônica Avançada).</p>

        <div class="secao-titulo">2. MÉTODOS DE ASSINATURA ELETRÔNICA</div>
        <p>O(A) COLABORADOR(A) declara estar ciente e de acordo que cada retirada ou devolução de EPI será confirmada eletronicamente mediante:</p>
        <p style="margin-left: 12px;">
            <b>a)</b> Validação Biométrica (impressão digital vinculada ao seu cadastro); ou<br>
            <b>b)</b> Senha Pessoal Intransferível (PIN de 4 dígitos), utilizada como redundância em caso de indisponibilidade do leitor biométrico ou desgaste temporário da digital.
        </p>
        <p>O(A) COLABORADOR(A) compromete-se a manter seu PIN pessoal em sigilo absoluto, não o compartilhando com terceiros, colegas ou supervisores.</p>

        <div class="secao-titulo">3. PROTEÇÃO DE DADOS PESSOAIS E BIOMETRIA (LGPD – Lei nº 13.709/2018)</div>
        <p>Em atendimento à Lei Geral de Proteção de Dados (art. 5º, II e art. 11, II, "a"), o(a) COLABORADOR(A) fica ciente de que:</p>
        <ul>
            <li>O sistema não armazena imagem da impressão digital, utilizando apenas código criptográfico (template/credencial) irreversível;</li>
            <li>Os dados coletados têm finalidade exclusiva de cumprir obrigação legal trabalhista e previdenciária (comprovação de fornecimento, uso e devolução de EPIs);</li>
            <li>As informações permanecerão armazenadas em ambiente protegido por criptografia e controle de acesso pelo prazo legal exigido pela legislação trabalhista e previdenciária.</li>
        </ul>

        <div class="local-data">
            <b>Local e Data:</b> {local_limpo}, {data_hoje_extenso}.
        </div>

        <div class="assinatura">
            <div class="linha-ass">{nome_limpo}<br><span style="font-weight:normal; font-size:9.5px;">Assinatura do(a) Colaborador(a)</span></div>
        </div>
    </body>
    </html>
    """
    return html_content


def renderizar_botao_imprimir_termo(
    empresa, nome, matricula, cargo, setor, cpf, cnpj="", local="", logo_url=""
):
    html_termo = gerar_html_termo_adesao(
        empresa, nome, matricula, cargo, setor, cpf, cnpj=cnpj, local=local, logo_url=logo_url
    )

    botao_html = """
        <div class="no-print" style="text-align: right; margin-bottom: 10px;">
            <button onclick="window.print()" style="padding: 7px 14px; font-size: 12px; font-weight: bold; cursor: pointer; border-radius: 6px; border: 1px solid #222; background: #e8eef5; color: #111;">
                🖨️ Imprimir / Salvar PDF
            </button>
        </div>
        <style>
            @media print {
                .no-print { display: none !important; }
            }
        </style>
    """
    html_pronto = html_termo.replace("<body>", f"<body>{botao_html}", 1)
    html_b64 = base64.b64encode(html_pronto.encode("utf-8")).decode("ascii")
    data_uri = f"data:text/html;charset=utf-8;base64,{html_b64}"

    st.markdown("---")
    st.markdown("#### 📄 Documento Oficial")

    st.link_button(
        "🖨️ Abrir Termo em Nova Aba para Imprimir",
        url=data_uri,
        use_container_width=True,
    )

    with st.expander(f"👁️ Pré-visualizar Termo de Adesão ({nome})"):
        components.html(html_termo, height=540, scrolling=True)
    )

    with st.expander(f"👁️ Pré-visualizar Termo de Adesão ({nome})"):
        components.html(html_termo, height=520, scrolling=True)

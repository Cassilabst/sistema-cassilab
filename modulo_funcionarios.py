import base64
from datetime import datetime
import hashlib
import json
import pandas as pd
import sqlite3
import streamlit as st
import streamlit.components.v1 as components


def _garantir_tabela_biometria_func(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS biometria_colaboradores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            empresa TEXT NOT NULL,
            funcionario TEXT NOT NULL,
            credential_id TEXT NOT NULL,
            public_key_info TEXT,
            dispositivo_info TEXT,
            ativo INTEGER DEFAULT 1,
            criado_em TEXT NOT NULL,
            UNIQUE(empresa, funcionario, credential_id)
        )
        """
    )
    conn.commit()

def _exibir_termo_adesao_pdf(
    db_name,
    empresa_nome,
    nome_func,
    matricula="",
    cpf="",
    cargo="",
    setor="",
    tipo_credencial="PIN / Biometria",
    hash_cadastro="",
    key_prefix="termo_func",
    cnpj_empresa="",
):
    data_emissao = datetime.now().strftime("%d/%m/%Y %H:%M")
    nome_limpo = str(nome_func or "").strip()
    empresa_limpa = str(empresa_nome or "Empresa").strip()
    cnpj_limpo = str(cnpj_empresa or "").strip()

    # Tenta buscar o CNPJ da empresa no banco caso não tenha sido passado
    if not cnpj_limpo and db_name and empresa_limpa:
        try:
            conn_emp = sqlite3.connect(db_name, timeout=10.0)
            cur_emp = conn_emp.cursor()
            cur_emp.execute(
                "SELECT cnpj FROM empresas WHERE empresa = ? OR razao_social = ? LIMIT 1",
                (empresa_limpa, empresa_limpa),
            )
            row_emp = cur_emp.fetchone()
            conn_emp.close()
            if row_emp and row_emp[0]:
                cnpj_limpo = str(row_emp[0]).strip()
        except Exception:
            pass

    html_termo = f"""
    <!DOCTYPE html>
    <html lang="pt-BR">
    <head>
    <meta charset="UTF-8">
    <title>Termo de Adesão - {nome_limpo}</title>
    <style>
        @page {{ size: A4 portrait; margin: 15mm; }}
        body {{ font-family: Arial, sans-serif; font-size: 11.5px; color: #111; line-height: 1.5; }}
        h2 {{ text-align: center; font-size: 13.5px; margin-bottom: 14px; text-transform: uppercase; border-bottom: 2px solid #000; padding-bottom: 6px; }}
        .box-dados {{ border: 1px solid #444; padding: 10px 12px; margin-bottom: 14px; background: #fafafa; font-size: 11px; line-height: 1.65; }}
        .secao-titulo {{ font-weight: bold; margin-top: 12px; margin-bottom: 4px; text-transform: uppercase; font-size: 11.5px; }}
        p {{ text-align: justify; margin: 6px 0; }}
        ul {{ margin: 6px 0 10px 20px; padding: 0; }}
        li {{ text-align: justify; margin-bottom: 4px; }}
        .local-data {{ margin-top: 22px; text-align: left; }}
        .assinatura {{ margin-top: 38px; text-align: center; }}
        .linha-ass {{ display: inline-block; width: 360px; border-top: 1px solid #000; padding-top: 4px; font-weight: bold; }}
        .hash-box {{ margin-top: 18px; font-size: 8.5px; color: #555; font-family: monospace; word-break: break-all; border-top: 1px dashed #999; padding-top: 6px; }}
    </style>
    </head>
    <body>
        <h2>TERMO DE ADESÃO AO REGISTRO ELETRÔNICO DE ENTREGA DE EPI E CIÊNCIA LGPD</h2>

        <div class="box-dados">
            <b>EMPRESA EMPREGADORA:</b> {empresa_limpa}<br>
            <b>CNPJ:</b> {cnpj_limpo or "____________________________________________________"}<br><br>
            <b>COLABORADOR(A):</b> {nome_limpo}<br>
            <b>CPF:</b> {cpf or "___________________________"} &nbsp;|&nbsp;
            <b>CARGO/FUNÇÃO:</b> {cargo or "___________________________"}
            {f"<br><b>MATRÍCULA:</b> {matricula} &nbsp;|&nbsp; <b>SETOR:</b> {setor or '—'}" if matricula or setor else ""}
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
            Local e Data: _______________________, ____ de ______________ de 20____.
        </div>

        <div class="assinatura">
            <div class="linha-ass">{nome_limpo}<br><span style="font-weight:normal; font-size:10px;">Assinatura do(a) Colaborador(a)</span></div>
        </div>

        <div class="hash-box">
            Emitido em: {data_emissao} | Credencial: {tipo_credencial} | Hash: {hash_cadastro or "Gerado no registro da credencial"}
        </div>
    </body>
    </html>
    """

    b64_termo = base64.b64encode(html_termo.encode("utf-8")).decode("utf-8")
    st.info(f"📄 **Termo de Adesão pronto para {nome_limpo}** ({tipo_credencial}).")
    components.html(
        f"""
        <button onclick="
            var win = window.open('', '_blank');
            var htmlContent = decodeURIComponent(escape(window.atob('{b64_termo}')));
            win.document.open();
            win.document.write(htmlContent);
            win.document.close();
            setTimeout(function(){{ win.focus(); win.print(); }}, 600);
        " style="background-color:#0b5ed7; color:white; border:none; padding:8px 16px; font-size:13px; font-weight:bold; border-radius:5px; cursor:pointer;">
            🖨️ IMPRIMIR / SALVAR TERMO DE ADESÃO (PDF)
        </button>
        """,
        height=46,
    )

@st.dialog("👥 Painel Executivo — Funcionários e Headcount", width="large")
def abrir_dashboard_funcionarios(df_func, empresa_nome):
    st.markdown(f"### 🏢 Visão Geral de Funcionários: **{empresa_nome}**")
    st.write(
        "Resumo analítico detalhado por setor e cargo (ideal para consultas rápidas)."
    )
    st.markdown("---")

    if df_func.empty:
        st.info("Nenhum dado encontrado para gerar o painel desta empresa.")
        return

    total = len(df_func)
    ativos = len(
        df_func[df_func["status"].str.contains("ativo", case=False, na=False)]
    )
    afastados = len(
        df_func[df_func["status"].str.contains("afastado", case=False, na=False)]
    )
    desligados = len(
        df_func[df_func["status"].str.contains("desligado", case=False, na=False)]
    )

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("👥 Total de Funcionários", total)
    col2.metric("🟢 Ativos", ativos)
    col3.metric("🟠 Afastados", afastados)
    col4.metric("🔴 Desligados", desligados)

    st.markdown("---")
    st.markdown("#### 📊 Distribuição por Setor")
    if "setor" in df_func.columns:
        resumo_setor = (
            df_func.groupby("setor")
            .size()
            .reset_index(name="Total de Funcionários")
        )
        resumo_setor = resumo_setor.rename(columns={"setor": "Setor"})
        est_setor = (
            resumo_setor.style.set_properties(**{"text-align": "center"})
            .set_table_styles([{"selector": "th", "props": [("text-align", "center")]}])
        )
        st.table(est_setor)

    st.markdown("---")
    st.markdown("#### 📊 Distribuição por Cargo / Função")
    if "cargo" in df_func.columns:
        resumo_cargo = (
            df_func.groupby("cargo")
            .size()
            .reset_index(name="Total de Funcionários")
        )
        resumo_cargo = resumo_cargo.rename(columns={"cargo": "Cargo / Função"})
        est_cargo = (
            resumo_cargo.style.set_properties(**{"text-align": "center"})
            .set_table_styles([{"selector": "th", "props": [("text-align", "center")]}])
        )
        st.table(est_cargo)


def renderizar_dashboard_funcionarios_fullscreen(df_func, empresa_nome):
    if st.button("⬅️ Voltar para Lista e Gestão", key="btn_voltar_gestao_func"):
        st.session_state["view_mode_func"] = "gestao"
        st.rerun()

    st.markdown("---")
    st.markdown(
        f"### 🏢 Dashboard Executivo (Tela Inteira) — Funcionários: **{empresa_nome}**"
    )
    st.write(
        "Visão analítica completa e detalhada, ideal para apresentações estratégicas com o cliente."
    )
    st.markdown("---")

    if df_func.empty:
        st.info("Nenhum dado encontrado para gerar o painel desta empresa.")
        return

    total = len(df_func)
    ativos = len(
        df_func[df_func["status"].str.contains("ativo", case=False, na=False)]
    )
    afastados = len(
        df_func[df_func["status"].str.contains("afastado", case=False, na=False)]
    )
    desligados = len(
        df_func[df_func["status"].str.contains("desligado", case=False, na=False)]
    )

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("👥 Total de Funcionários", total)
    col2.metric("🟢 Ativos", ativos)
    col3.metric("🟠 Afastados", afastados)
    col4.metric("🔴 Desligados", desligados)

    st.markdown("---")

    col_esq, col_dir = st.columns(2)

    with col_esq:
        st.markdown("#### 📊 Distribuição por Setor")
        if "setor" in df_func.columns:
            resumo_setor = (
                df_func.groupby("setor")
                .size()
                .reset_index(name="Total de Funcionários")
            )
            resumo_setor = resumo_setor.rename(columns={"setor": "Setor"})
            est_setor = (
                resumo_setor.style.set_properties(**{"text-align": "center"})
                .set_table_styles([{"selector": "th", "props": [("text-align", "center")]}])
            )
            st.table(est_setor)

    with col_dir:
        st.markdown("#### 📊 Distribuição por Cargo / Função")
        if "cargo" in df_func.columns:
            resumo_cargo = (
                df_func.groupby("cargo")
                .size()
                .reset_index(name="Total de Funcionários")
            )
            resumo_cargo = resumo_cargo.rename(columns={"cargo": "Cargo / Função"})
            est_cargo = (
                resumo_cargo.style.set_properties(**{"text-align": "center"})
                .set_table_styles([{"selector": "th", "props": [("text-align", "center")]}])
            )
            st.table(est_cargo)

    st.markdown("---")
    st.markdown("#### 🔍 Lista Resumida de Acompanhamento")
    colunas_mostrar = [
        c
        for c in ["matricula", "funcionario", "cargo", "setor", "status"]
        if c in df_func.columns
    ]
    st.dataframe(
        df_func[colunas_mostrar] if colunas_mostrar else df_func,
        use_container_width=True,
        hide_index=True,
    )


def renderizar_aba_funcionarios(
    DB_NAME,
    is_admin,
    emp_usuario,
    pode_lancar,
    pode_editar,
    pode_excluir,
    get_empresas,
    get_cargos_por_empresa,
    get_setores_por_empresa,
    formatar_titulo,
    formatar_cpf,
    validar_e_formatar_data_input,
    limpar_status_banco,
    atualizar_filtro_empresa,
    registrar_log,
    formatar_data_br,
    formatar_status_visual,
    formatar_colunas_tabela,
    adicionar_numeracao,
    reset_func_selection,
    dialog_editar_funcionario,
):
    st.title("👥 Gestão de Funcionários")

    if "view_mode_func" not in st.session_state:
        st.session_state["view_mode_func"] = "gestao"

    empresas_cad = get_empresas()
    if is_admin:
        empresa_global = st.session_state.get("empresa_global", "Todas")
        if empresa_global != "Todas":
            empresa_selecionada = empresa_global
        else:
            opcoes_emp = ["Todas"] + empresas_cad
            idx_sel = (
                opcoes_emp.index(empresa_global)
                if empresa_global in opcoes_emp
                else 0
            )
            empresa_selecionada = st.selectbox(
                "🏢 Selecione a Empresa", opcoes_emp, index=idx_sel, key="sel_func_admin"
            )
            if empresa_selecionada != empresa_global:
                st.session_state["empresa_global"] = empresa_selecionada
    else:
        empresa_selecionada = emp_usuario

    if isinstance(empresa_selecionada, bool):
        empresa_selecionada = "Todas"

    st.markdown(
        f"<h3 style='color: #2980b9; margin-top: -10px;'>🏢 Empresa: <b>{empresa_selecionada}</b></h3>",
        unsafe_allow_html=True,
    )
    st.markdown("---")

    conn = sqlite3.connect(DB_NAME, timeout=10.0)
    df = pd.read_sql("SELECT * FROM base_funcionarios", conn)
    conn.close()

    if not df.empty and "funcionario" in df.columns:
        df = df.sort_values(
            by="funcionario", key=lambda x: x.astype(str).str.lower()
        )

    if not df.empty and "empresa" in df.columns:
        if is_admin and empresa_selecionada != "Todas":
            df = df[
                df["empresa"].astype(str).str.strip().str.lower()
                == str(empresa_selecionada).strip().lower()
            ]
        elif not is_admin:
            df = df[
                df["empresa"].astype(str).str.strip().str.lower()
                == str(empresa_selecionada).strip().lower()
            ]
        df = df.drop(columns=["empresa"])

    if st.session_state["view_mode_func"] == "dashboard":
        renderizar_dashboard_funcionarios_fullscreen(
            df, empresa_selecionada if empresa_selecionada else "Geral"
        )
        return

    aba_lista, aba_novo = st.tabs(["📋 Lista e Gestão", "➕ Novo Funcionário"])

    with aba_lista:
        col_b1, col_b2 = st.columns([0.4, 0.6])
        with col_b1:
            if st.button(
                "📊 Abrir Dashboard Executivo (Tela Inteira)",
                use_container_width=True,
                type="primary",
                key="btn_dash_func_fs",
            ):
                st.session_state["view_mode_func"] = "dashboard"
                st.rerun()

        st.markdown("---")
        st.markdown("<div id='ancora_funcionarios'></div>", unsafe_allow_html=True)
        st.markdown(
            "<script>window.location.hash = 'ancora_funcionarios';</script>",
            unsafe_allow_html=True,
        )

        st.markdown("### 📋 Registos de Funcionários e Gestão")
        if df.empty:
            st.info("Nenhum registo de funcionários encontrado.")
        else:
            df_edit = df.copy()
            df_edit["_id_banco"] = (
                df_edit["id"] if "id" in df_edit.columns else df.index
            )
            if "id" in df_edit.columns:
                df_edit = df_edit.drop(columns=["id"])

            if "sel_id_func" not in st.session_state:
                st.session_state["sel_id_func"] = None

            df_edit["Selecionar"] = (
                df_edit["_id_banco"] == st.session_state["sel_id_func"]
            )
            cols_func_ord = [
                "Selecionar",
                "_id_banco",
                "matricula",
                "funcionario",
                "cargo",
                "setor",
                "cpf",
                "data_admissao",
                "data_nascimento",
                "pin_colaborador",
                "termo_adesao",
                "status",
            ]
            df_func_sel = df_edit[[c for c in cols_func_ord if c in df_edit.columns]]

            # --- MASCARAR O PIN NA TABELA PARA SEGURANÇA E COMPLIANCE ---
            if "pin_colaborador" in df_func_sel.columns:
              df_func_sel["pin_colaborador"] = df_func_sel["pin_colaborador"].apply(
                  lambda x: "****" if pd.notna(x) and str(x).strip() and str(x) != "None" else "Não Cadastrado"
              )
            
            df_fmt = formatar_colunas_tabela(df_func_sel)
            df_fmt = adicionar_numeracao(df_fmt)
            
            edit_df = st.data_editor(
                df_fmt,
                hide_index=True,
                num_rows="fixed",
                key="editor_selecao_funcionarios",
                use_container_width=True,
                column_config={
                    "Selecionar": st.column_config.CheckboxColumn(
                        "Selecionar", required=True, pinned=True
                    ),
                    "_id_banco": None,
                    "Nº": st.column_config.NumberColumn(
                        "Nº", disabled=True, pinned=True
                    ),
                    "funcionario": st.column_config.TextColumn(
                        "Funcionário", disabled=True, pinned=True
                    ),
                    # --- CAMPOS PARA A ASSINATURA ELETRÔNICA (Exibição Segura) ---
                    "pin_colaborador": st.column_config.TextColumn(
                        "PIN Cadastrado", 
                        help="Senha confidencial do colaborador (Protegida contra edição direta)",
                        disabled=True,
                        width="small"
                    ),
                    "termo_adesao": st.column_config.CheckboxColumn(
                        "Termo Assinado?", 
                        help="Marque se o colaborador já assinou o Termo de Adesão ao EPI Eletrônico",
                        default=False
                    ),
                },
            )

            # Gestão de seleção única (Evita conflitos e loop de abertura do pop-up)
            curr_f = edit_df[edit_df["Selecionar"] == True]["_id_banco"].tolist()
            new_f = [f_id for f_id in curr_f if f_id != st.session_state["sel_id_func"]]
            if new_f:
                st.session_state["sel_id_func"] = new_f[-1]
                st.rerun()
            elif not curr_f and st.session_state["sel_id_func"] is not None:
                st.session_state["sel_id_func"] = None

            sel_funcs = edit_df[edit_df["Selecionar"] == True]

            st.markdown("")
            col_btn_ed, col_btn_ex = st.columns(2)

            # BOTÃO EDITAR (Abre o Pop-up com segurança)
            if col_btn_ed.button("✏️ Editar Funcionário Selecionado", use_container_width=True):
                if pode_editar:
                    if len(sel_funcs) == 1:
                        id_para_editar = int(sel_funcs.iloc[0]["_id_banco"])
                        st.session_state["modal_edit_func_id"] = id_para_editar
                        if "editor_selecao_funcionarios" in st.session_state:
                            del st.session_state["editor_selecao_funcionarios"]
                        st.rerun()
                    else:
                        st.warning("⚠️ Selecione um único funcionário marcando o quadradinho.")
                else:
                    st.warning("🔒 Seu perfil não possui permissão para editar.")

            # BOTÃO EXCLUIR EM CASCATA
            if col_btn_ex.button("🗑️ Excluir Funcionário Selecionado", use_container_width=True, key="btn_excluir_func_direto"):
                if not pode_excluir:
                    st.warning("🔒 Seu perfil não possui permissão para excluir.")
                else:
                    id_a_apagar = None
                    
                    if 'editor_selecao_funcionarios' in st.session_state:
                        df_editor_atual = st.session_state['editor_selecao_funcionarios']
                        if isinstance(df_editor_atual, pd.DataFrame) and "Selecionar" in df_editor_atual.columns:
                            selecionados = df_editor_atual[df_editor_atual["Selecionar"] == True]
                            if not selecionados.empty:
                                id_a_apagar = int(selecionados.iloc[0]["_id_banco"])

                    if not id_a_apagar and not sel_funcs.empty:
                        id_a_apagar = int(sel_funcs.iloc[0]["_id_banco"])

                    if id_a_apagar:
                        conn = sqlite3.connect(DB_NAME, timeout=10.0)
                        cursor = conn.cursor()
                        
                        cursor.execute("SELECT funcionario FROM base_funcionarios WHERE id = ?", (id_a_apagar,))
                        row_func = cursor.fetchone()
                        nome_colaborador = row_func[0] if row_func else None
                        
                        cursor.execute("DELETE FROM base_funcionarios WHERE id = ?", (id_a_apagar,))
                        
                        if nome_colaborador:
                            cursor.execute("DELETE FROM exames WHERE funcionario = ?", (nome_colaborador,))
                            
                            try:
                                cursor.execute("DELETE FROM cad_treinamentos WHERE funcionario = ?", (nome_colaborador,))
                            except Exception:
                                try:
                                    cursor.execute("DELETE FROM cad_treinamentos WHERE nome = ?", (nome_colaborador,))
                                except Exception:
                                    pass
                
                            try:
                                cursor.execute("DELETE FROM cad_epis WHERE funcionario = ?", (nome_colaborador,))
                            except Exception:
                                try:
                                    cursor.execute("DELETE FROM cad_epis WHERE nome = ?", (nome_colaborador,))
                                except Exception:
                                    pass
                
                            try:
                                cursor.execute("DELETE FROM absenteismo WHERE funcionario = ?", (nome_colaborador,))
                            except Exception:
                                try:
                                    cursor.execute("DELETE FROM absenteismo WHERE nome = ?", (nome_colaborador,))
                                except Exception:
                                    pass
                        
                        conn.commit()
                        conn.close()

                        if "editor_selecao_funcionarios" in st.session_state:
                            del st.session_state["editor_selecao_funcionarios"]
                        st.session_state["sel_id_func"] = None
                        
                        registrar_log(
                            st.session_state.get("nome_usuario", "Desconhecido"),
                            empresa_selecionada,
                            f"Excluiu colaborador ID {id_a_apagar} ({nome_colaborador}) em cascata",
                        )
                        st.success("✅ Funcionário excluído com sucesso de todo o sistema!")
                        st.rerun()
                    else:
                        st.warning("⚠️ Por favor, marque o quadradinho (checkbox) do funcionário que deseja excluir.")

            # DISPARADOR SEGURO DO MODAL DE EDIÇÃO (Evita o fechamento indesejado)
            if st.session_state.get("modal_edit_func_id"):
                id_ed = st.session_state["modal_edit_func_id"]
                st.session_state["modal_edit_func_id"] = None
                if callable(dialog_editar_funcionario):
                    dialog_editar_funcionario(id_ed)

    with aba_novo:
        st.markdown("### ➕ Cadastrar Novo Funcionário")
        if not pode_lancar:
            st.warning("🔒 Seu perfil não possui permissão para realizar lançamentos.")
        else:
            if is_admin:
                emp_global_atual = st.session_state.get("empresa_global", "Todas")
                emp_alvo_novo = (
                    emp_global_atual
                    if emp_global_atual != "Todas"
                    else (empresas_cad[0] if empresas_cad else "")
                )
            else:
                emp_alvo_novo = emp_usuario

            with st.form("form_novo_funcionario"):
                mat_in = st.text_input("Matrícula")
                nome_in = st.text_input("Nome Completo")

                cargos_emp = get_cargos_por_empresa(emp_alvo_novo)
                if cargos_emp:
                    cargo_in = st.selectbox("Cargo", cargos_emp)
                else:
                    cargo_in = st.text_input("Cargo")

                setores_emp = get_setores_por_empresa(emp_alvo_novo)
                if setores_emp:
                    setor_in = st.selectbox("Setor", setores_emp)
                else:
                    setor_in = st.text_input("Setor")

                cpf_in = st.text_input("CPF")
                dt_adm = st.text_input(
                    "Data de Admissão", value=datetime.today().strftime("%d/%m/%Y")
                )
                dt_nasc = st.text_input("Data de Nascimento (DD/MM/AAAA)", value="")
                
                # --- CAMPOS PARA ASSINATURA ELETRÔNICA NO NOVO CADASTRO ---
                st.markdown("---")
                st.markdown("#### 🔑 Configuração de Assinatura Eletrônica (Opcional)")
                pin_in = st.text_input("PIN Inicial (4 Dígitos)", max_chars=4, help="Senha numérica de 4 dígitos para assinatura eletrônica de EPIs")
                termo_in = st.checkbox("Termo de Adesão ao EPI Eletrônico Assinado", value=False)

                btn_salvar_f = st.form_submit_button("Salvar Novo Funcionário")
                if btn_salvar_f:
                    if nome_in.strip():
                        pin_limpo = str(pin_in).strip()
                        termo_final = 1 if (termo_in or pin_limpo) else 0
                        hash_pin_cad = (
                            hashlib.sha256(
                                f"{emp_alvo_novo}|{nome_in.strip()}|{pin_limpo}|{datetime.now().isoformat()}".encode("utf-8")
                            ).hexdigest()
                            if pin_limpo
                            else ""
                        )

                        conn = sqlite3.connect(DB_NAME, timeout=10.0)
                        try:
                            conn.execute("ALTER TABLE base_funcionarios ADD COLUMN pin_colaborador TEXT;")
                        except Exception:
                            pass
                        try:
                            conn.execute("ALTER TABLE base_funcionarios ADD COLUMN termo_adesao INTEGER DEFAULT 0;")
                        except Exception:
                            pass

                        conn.execute(
                            """
                            INSERT INTO base_funcionarios (empresa, matricula, funcionario, cargo, setor, cpf, data_admissao, status, data_nascimento, pin_colaborador, termo_adesao)
                            VALUES (?, ?, ?, ?, ?, ?, ?, 'Ativo', ?, ?, ?)
                            """,
                            (
                                emp_alvo_novo,
                                str(mat_in).strip(),
                                formatar_titulo(nome_in),
                                formatar_titulo(cargo_in),
                                formatar_titulo(setor_in),
                                formatar_cpf(cpf_in),
                                validar_e_formatar_data_input(dt_adm),
                                validar_e_formatar_data_input(dt_nasc) if dt_nasc else "",
                                pin_limpo,
                                termo_final,
                            ),
                        )
                        conn.commit()
                        conn.close()

                        if pin_limpo:
                            st.session_state["ultimo_termo_adesao"] = {
                                "empresa": emp_alvo_novo,
                                "funcionario": formatar_titulo(nome_in),
                                "matricula": str(mat_in).strip(),
                                "cpf": formatar_cpf(cpf_in),
                                "cargo": formatar_titulo(cargo_in),
                                "setor": formatar_titulo(setor_in),
                                "tipo_credencial": "PIN (4 dígitos)",
                                "hash_cadastro": hash_pin_cad,
                            }

                        st.session_state["msg_sucesso"] = (
                            "✅ Funcionário cadastrado com sucesso!"
                        )
                        registrar_log(
                            st.session_state.get("nome_usuario", "Desconhecido"),
                            empresa_selecionada,
                            f"Cadastrou funcionário: {formatar_titulo(nome_in)}",
                        )
                        st.rerun()
                    else:
                        st.error("Preencha o nome do funcionário.")

            st.markdown("---")
            st.markdown("#### 🖐️ Cadastrar Biometria do Colaborador (WebAuthn)")

            conn_f_bio = sqlite3.connect(DB_NAME, timeout=10.0)
            _garantir_tabela_biometria_func(conn_f_bio)
            df_funcs_bio = pd.read_sql(
                "SELECT funcionario FROM base_funcionarios WHERE empresa = ? ORDER BY funcionario ASC",
                conn_f_bio,
                params=(emp_alvo_novo,),
            )
            lista_funcs_bio = (
                df_funcs_bio["funcionario"].dropna().unique().tolist()
                if not df_funcs_bio.empty
                else []
            )

            if not lista_funcs_bio:
                st.info("ℹ️ Cadastre um funcionário primeiro para vincular a biometria.")
            else:
                func_bio_alvo = st.selectbox(
                    "Selecione o Colaborador para Cadastrar Biometria",
                    lista_funcs_bio,
                    key="sel_func_cad_bio",
                )
                disp_bio_in = st.text_input(
                    "Identificação do Dispositivo / Leitor",
                    value="Dispositivo / Navegador WebAuthn",
                    key="txt_disp_cad_bio",
                )

                df_bio_cadastradas = pd.read_sql(
                    """
                    SELECT id, dispositivo_info, criado_em, ativo
                    FROM biometria_colaboradores
                    WHERE empresa = ? AND funcionario = ? AND ativo = 1
                    ORDER BY id DESC
                    """,
                    conn_f_bio,
                    params=(emp_alvo_novo, func_bio_alvo),
                )
                conn_f_bio.close()

                if not df_bio_cadastradas.empty:
                    st.success(
                        f"✅ {len(df_bio_cadastradas)} biometria(s) ativa(s) para"
                        f" **{func_bio_alvo}**."
                    )

                webauthn_reg_html = f"""
                <div style="padding: 6px 0;">
                    <button type="button" id="btn_cad_bio_func"
                        style="background:#198754;color:#fff;border:none;padding:8px 14px;border-radius:6px;cursor:pointer;font-weight:600;">
                        🖐️ Capturar / Cadastrar Biometria Agora
                    </button>
                    <span id="msg_cad_bio_func" style="margin-left:10px;font-size:13px;"></span>
                </div>
                <script>
                const btnCadBio = document.getElementById("btn_cad_bio_func");
                const msgCadBio = document.getElementById("msg_cad_bio_func");
                btnCadBio.addEventListener("click", async () => {{
                    msgCadBio.textContent = "Aguardando leitura biométrica no dispositivo...";
                    try {{
                        if (!window.PublicKeyCredential) {{
                            throw new Error("WebAuthn não suportado neste navegador/contexto.");
                        }}
                        const challenge = new Uint8Array(32);
                        window.crypto.getRandomValues(challenge);
                        const userId = new Uint8Array(16);
                        window.crypto.getRandomValues(userId);
                        const cred = await navigator.credentials.create({{
                            publicKey: {{
                                rp: {{ name: "Cassilab & Izitus - Controle de EPI" }},
                                user: {{
                                    id: userId,
                                    name: "{func_bio_alvo}",
                                    displayName: "{func_bio_alvo}"
                                }},
                                challenge: challenge,
                                pubKeyCredParams: [{{ alg: -7, type: "public-key" }}, {{ alg: -257, type: "public-key" }}],
                                authenticatorSelection: {{
                                    userVerification: "required",
                                    residentKey: "discouraged"
                                }},
                                timeout: 60000
                            }}
                        }});
                        const rawIdBytes = new Uint8Array(cred.rawId);
                        let rawIdB64 = "";
                        for (let i = 0; i < rawIdBytes.length; i++) {{
                            rawIdB64 += String.fromCharCode(rawIdBytes[i]);
                        }}
                        const credIdBase64 = btoa(rawIdB64);
                        const payload = btoa(JSON.stringify({{
                            cred_id: credIdBase64,
                            disp: "WebAuthn"
                        }}));
                        const url = new URL(window.parent.location.href);
                        url.searchParams.set("bio_reg", payload);
                        window.parent.history.replaceState({{}}, "", url.toString());
                        msgCadBio.style.color = "green";
                        msgCadBio.textContent = "✅ Biometria capturada! Clique em 'Salvar Biometria no Cadastro'.";
                    }} catch (err) {{
                        msgCadBio.style.color = "#c0392b";
                        msgCadBio.textContent = "❌ Erro ao capturar biometria: " + err.message;
                    }}
                }});
                </script>
                """
                components.html(webauthn_reg_html, height=52)

                bio_reg_param = st.query_params.get("bio_reg")
                if bio_reg_param:
                    st.session_state["bio_reg_pendente"] = str(bio_reg_param)

                if st.button(
                    "💾 Salvar Biometria no Cadastro",
                    type="primary",
                    key="btn_salvar_bio_cad",
                ):
                    token_reg = st.session_state.get("bio_reg_pendente") or st.query_params.get("bio_reg")
                    if not token_reg:
                        st.error("❌ Capture a biometria primeiro clicando em 'Capturar / Cadastrar Biometria Agora'.")
                    else:
                        try:
                            dec = json.loads(base64.b64decode(str(token_reg)).decode("utf-8"))
                            cred_id_salvo = str(dec.get("cred_id", "")).strip()
                        except Exception:
                            cred_id_salvo = str(token_reg).strip()

                        if not cred_id_salvo:
                            st.error("❌ Credencial biométrica inválida.")
                        else:
                            data_hora_bio = datetime.now().strftime("%d/%m/%Y %H:%M")
                            hash_bio_cad = hashlib.sha256(
                                f"{emp_alvo_novo}|{func_bio_alvo}|{cred_id_salvo}|{data_hora_bio}".encode("utf-8")
                            ).hexdigest()

                            conn_ins_bio = sqlite3.connect(DB_NAME, timeout=10.0)
                            _garantir_tabela_biometria_func(conn_ins_bio)
                            conn_ins_bio.execute(
                                """
                                INSERT OR REPLACE INTO biometria_colaboradores (
                                    empresa, funcionario, credential_id, public_key_info,
                                    dispositivo_info, ativo, criado_em
                                )
                                VALUES (?, ?, ?, ?, ?, 1, ?)
                                """,
                                (
                                    emp_alvo_novo,
                                    func_bio_alvo,
                                    cred_id_salvo,
                                    "webauthn_public_key_local",
                                    disp_bio_in.strip() or "WebAuthn",
                                    data_hora_bio,
                                ),
                            )
                            try:
                                conn_ins_bio.execute(
                                    "ALTER TABLE base_funcionarios ADD COLUMN termo_adesao INTEGER DEFAULT 0;"
                                )
                            except Exception:
                                pass
                            conn_ins_bio.execute(
                                "UPDATE base_funcionarios SET termo_adesao = 1 WHERE empresa = ? AND funcionario = ?",
                                (emp_alvo_novo, func_bio_alvo),
                            )
                            df_f_termo = pd.read_sql(
                                "SELECT matricula, cpf, cargo, setor FROM base_funcionarios WHERE empresa = ? AND funcionario = ? LIMIT 1",
                                conn_ins_bio,
                                params=(emp_alvo_novo, func_bio_alvo),
                            )
                            conn_ins_bio.commit()
                            conn_ins_bio.close()

                            r_f = df_f_termo.iloc[0] if not df_f_termo.empty else {}
                            st.session_state["ultimo_termo_adesao"] = {
                                "empresa": emp_alvo_novo,
                                "funcionario": func_bio_alvo,
                                "matricula": str(r_f.get("matricula", "") or ""),
                                "cpf": str(r_f.get("cpf", "") or ""),
                                "cargo": str(r_f.get("cargo", "") or ""),
                                "setor": str(r_f.get("setor", "") or ""),
                                "tipo_credencial": "Biometria (WebAuthn)",
                                "hash_cadastro": hash_bio_cad,
                            }

                            if "bio_reg_pendente" in st.session_state:
                                del st.session_state["bio_reg_pendente"]
                            if "bio_reg" in st.query_params:
                                del st.query_params["bio_reg"]

                            registrar_log(
                                st.session_state.get("nome_usuario", "Desconhecido"),
                                emp_alvo_novo,
                                f"Cadastrou biometria (WebAuthn) para {func_bio_alvo}",
                            )
                            st.success(f"✅ Biometria vinculada a **{func_bio_alvo}** com sucesso!")
                            st.rerun()

            if st.session_state.get("ultimo_termo_adesao"):
                dados_t = st.session_state["ultimo_termo_adesao"]
                st.markdown("---")
                _exibir_termo_adesao_pdf(
                    DB_NAME,
                    empresa_nome=dados_t.get("empresa", ""),
                    nome_func=dados_t.get("funcionario", ""),
                    matricula=dados_t.get("matricula", ""),
                    cpf=dados_t.get("cpf", ""),
                    cargo=dados_t.get("cargo", ""),
                    setor=dados_t.get("setor", ""),
                    tipo_credencial=dados_t.get("tipo_credencial", "PIN / Biometria"),
                    hash_cadastro=dados_t.get("hash_cadastro", ""),
                )

import json
import os
import sqlite3
from datetime import datetime
import pandas as pd
import streamlit as st

ABAS_SISTEMA_EMPRESA = [
    "Dashboard / Visão Geral",
    "Gestão de Funcionários",
    "Treinamentos",
    "Exames Ocupacionais",
    "Controle de Absenteísmo",
    "Controle de EPIs",
    "Controle de Extintores",
    "Controle de Documentos",
    "Acervo Técnico",
    "Alterar Senha",
    "Relatórios Consolidados",
    "Emissor de Ordem de Serviço",
    "Consulta de CAs",
    "Normas Regulamentadoras",
    "Checklists",
]

PADRAO_EMPRESA_LABEL = "Padrão da Empresa (sem regra individual)"


def _garantir_tabela_permissoes_empresa(db_name):
    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS permissoes_abas_empresa (
                empresa_nome TEXT PRIMARY KEY,
                tudo_liberado INTEGER NOT NULL DEFAULT 1,
                abas_json TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS permissoes_abas_usuario (
                empresa_nome TEXT NOT NULL,
                usuario_nome TEXT NOT NULL,
                tudo_liberado INTEGER NOT NULL DEFAULT 1,
                abas_json TEXT NOT NULL,
                PRIMARY KEY (empresa_nome, usuario_nome)
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def _carregar_perm_empresa(db_name, empresa_nome):
    _garantir_tabela_permissoes_empresa(db_name)
    emp_key = str(empresa_nome or "").strip().upper()
    if not emp_key:
        return True, list(ABAS_SISTEMA_EMPRESA)

    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        row = conn.execute(
            """
            SELECT tudo_liberado, abas_json
            FROM permissoes_abas_empresa
            WHERE UPPER(TRIM(empresa_nome)) = ?
            """,
            (emp_key,),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        return True, list(ABAS_SISTEMA_EMPRESA)

    tudo_flag = bool(row[0])
    try:
        abas = [a for a in json.loads(row[1]) if a in ABAS_SISTEMA_EMPRESA]
    except Exception:
        abas = list(ABAS_SISTEMA_EMPRESA)

    return (True, list(ABAS_SISTEMA_EMPRESA)) if tudo_flag else (False, abas)


def _salvar_perm_empresa(db_name, empresa_nome, tudo_liberado, abas_selecionadas):
    _garantir_tabela_permissoes_empresa(db_name)
    emp_key = str(empresa_nome or "").strip().upper()
    if not emp_key:
        return
    abas_finais = (
        list(ABAS_SISTEMA_EMPRESA)
        if tudo_liberado
        else [a for a in abas_selecionadas if a in ABAS_SISTEMA_EMPRESA]
    )

    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        conn.execute(
            """
            INSERT INTO permissoes_abas_empresa (empresa_nome, tudo_liberado, abas_json)
            VALUES (?, ?, ?)
            ON CONFLICT(empresa_nome) DO UPDATE SET
                tudo_liberado = excluded.tudo_liberado,
                abas_json = excluded.abas_json
            """,
            (emp_key, 1 if tudo_liberado else 0, json.dumps(abas_finais)),
        )
        conn.commit()
    finally:
        conn.close()


def _carregar_perm_usuario(db_name, empresa_nome, usuario_nome):
    """Retorna (existe_regra_propria, tudo_liberado, lista_abas)."""
    _garantir_tabela_permissoes_empresa(db_name)
    emp_key = str(empresa_nome or "").strip().upper()
    usr_key = str(usuario_nome or "").strip().upper()
    if not emp_key or not usr_key:
        return False, True, list(ABAS_SISTEMA_EMPRESA)

    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        row = conn.execute(
            """
            SELECT tudo_liberado, abas_json
            FROM permissoes_abas_usuario
            WHERE UPPER(TRIM(empresa_nome)) = ?
              AND UPPER(TRIM(usuario_nome)) = ?
            """,
            (emp_key, usr_key),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        return False, True, list(ABAS_SISTEMA_EMPRESA)

    tudo_flag = bool(row[0])
    try:
        abas = [a for a in json.loads(row[1]) if a in ABAS_SISTEMA_EMPRESA]
    except Exception:
        abas = list(ABAS_SISTEMA_EMPRESA)

    if tudo_flag:
        return True, True, list(ABAS_SISTEMA_EMPRESA)
    return True, False, abas


def _salvar_perm_usuario(db_name, empresa_nome, usuario_nome, tudo_liberado, abas_selecionadas):
    _garantir_tabela_permissoes_empresa(db_name)
    emp_key = str(empresa_nome or "").strip().upper()
    usr_key = str(usuario_nome or "").strip().upper()
    if not emp_key or not usr_key:
        return
    abas_finais = (
        list(ABAS_SISTEMA_EMPRESA)
        if tudo_liberado
        else [a for a in abas_selecionadas if a in ABAS_SISTEMA_EMPRESA]
    )

    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        conn.execute(
            """
            INSERT INTO permissoes_abas_usuario (empresa_nome, usuario_nome, tudo_liberado, abas_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(empresa_nome, usuario_nome) DO UPDATE SET
                tudo_liberado = excluded.tudo_liberado,
                abas_json = excluded.abas_json
            """,
            (emp_key, usr_key, 1 if tudo_liberado else 0, json.dumps(abas_finais)),
        )
        conn.commit()
    finally:
        conn.close()


def _remover_perm_usuario(db_name, empresa_nome, usuario_nome):
    _garantir_tabela_permissoes_empresa(db_name)
    emp_key = str(empresa_nome or "").strip().upper()
    usr_key = str(usuario_nome or "").strip().upper()
    if not emp_key or not usr_key:
        return

    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        conn.execute(
            """
            DELETE FROM permissoes_abas_usuario
            WHERE UPPER(TRIM(empresa_nome)) = ?
              AND UPPER(TRIM(usuario_nome)) = ?
            """,
            (emp_key, usr_key),
        )
        conn.commit()
    finally:
        conn.close()


def obter_abas_permitidas_empresa(db_name, empresa_nome, usuario_nome=None):
    """Prioriza a regra individual do funcionário; se não existir, usa a da empresa."""
    if usuario_nome:
        tem_regra, tudo_usr, abas_usr = _carregar_perm_usuario(db_name, empresa_nome, usuario_nome)
        if tem_regra:
            return list(ABAS_SISTEMA_EMPRESA) if tudo_usr else abas_usr

    tudo_emp, abas_emp = _carregar_perm_empresa(db_name, empresa_nome)
    return list(ABAS_SISTEMA_EMPRESA) if tudo_emp else abas_emp


def renderizar_aba_admin(
    DB_NAME,
    is_admin,
    enviar_email_smtp_func,
    adicionar_numeracao_func,
    registrar_log_func
):
    if not is_admin:
        st.warning("🔒 Área exclusiva para o Administrador.")
    else:
        conn_init = sqlite3.connect(DB_NAME, timeout=10.0)
        cursor_init = conn_init.cursor()
        cursor_init.execute('''
            CREATE TABLE IF NOT EXISTS configuracoes_email (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT,
                senha_app TEXT
            )
        ''')
        cursor_init.execute('''
            CREATE TABLE IF NOT EXISTS usuarios_sistema (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT,
                cpf TEXT,
                empresa TEXT,
                email TEXT,
                celular TEXT,
                senha TEXT,
                status TEXT,
                nivel_permissao TEXT
            )
        ''')
        conn_init.commit()
        conn_init.close()
        _garantir_tabela_permissoes_empresa(DB_NAME)

        col_h1, col_h2 = st.columns([0.8, 0.2])
        with col_h1: st.title("🛠️ Painel Administrativo e Configurações")
        with col_h2:
            st.write("")
            if st.button("🔄 Atualizar Aba", key="btn_atualizar_admin"): st.rerun()

        st.subheader("📧 Configuração de E-mail (Gmail - Senha de App)")
        st.markdown("Insira o seu e-mail do Gmail e a **Senha de Aplicativo** gerada na sua conta Google para habilitar o envio de e-mails.")
        
        conn = sqlite3.connect(DB_NAME, timeout=10.0)
        try:
            df_cfg_mail = pd.read_sql("SELECT email, senha_app FROM configuracoes_email LIMIT 1", conn)
        except Exception:
            df_cfg_mail = pd.DataFrame()
        conn.close()
        
        val_email = df_cfg_mail.iloc[0]["email"] if not df_cfg_mail.empty and "email" in df_cfg_mail.columns and pd.notna(df_cfg_mail.iloc[0]["email"]) else ""
        email_salvo = str(val_email) if val_email is not None and str(val_email).lower() != "nan" else ""

        val_senha = df_cfg_mail.iloc[0]["senha_app"] if not df_cfg_mail.empty and "senha_app" in df_cfg_mail.columns and pd.notna(df_cfg_mail.iloc[0]["senha_app"]) else ""
        senha_salva = str(val_senha) if val_senha is not None and str(val_senha).lower() != "nan" else ""
        
        with st.form("form_config_email"):
            c_em1, c_em2 = st.columns(2)
            input_email_remetente = c_em1.text_input("E-mail do Remetente (Gmail)", value=email_salvo)
            input_senha_app = c_em2.text_input("Senha de Aplicativo (16 dígitos)", value=senha_salva, type="password")
            btn_salvar_config_email = c_em1.form_submit_button("💾 Salvar Configurações de E-mail", use_container_width=True)
            
            if btn_salvar_config_email:
                conn = sqlite3.connect(DB_NAME, timeout=10.0)
                cursor = conn.cursor()
                cursor.execute("DELETE FROM configuracoes_email")
                cursor.execute("INSERT INTO configuracoes_email (email, senha_app) VALUES (?, ?)", (input_email_remetente.strip(), input_senha_app.strip()))
                conn.commit()
                conn.close()
                st.session_state["msg_sucesso"] = "✅ Configurações de e-mail salvas com sucesso!"
                registrar_log_func("Administrador", "Todas", "Atualizou configurações de e-mail SMTP")
                st.rerun()

        st.markdown("---")
        st.subheader("📋 Histórico de Alertas Enviados (Controle Anti-Duplicidade)")
        st.markdown("Aqui você pode visualizar diretamente os registros de itens que já foram notificados por e-mail para evitar envios duplicados:")
        
        conn = sqlite3.connect(DB_NAME, timeout=10.0)
        try:
            df_alertas_hist = pd.read_sql("SELECT id, empresa, tipo_item, item_id, data_vencimento, data_envio FROM alertas_enviados ORDER BY id DESC LIMIT 100", conn)
        except Exception:
            df_alertas_hist = pd.DataFrame()
        conn.close()
        
        if not df_alertas_hist.empty:
            df_alertas_exib = df_alertas_hist.rename(columns={
                "id": "ID", "empresa": "Empresa", "tipo_item": "Tipo de Item",
                "item_id": "ID do Item", "data_vencimento": "Data de Vencimento", "data_envio": "Data/Hora do Envio"
            })
            df_alertas_exib = adicionar_numeracao_func(df_alertas_exib)
            st.dataframe(df_alertas_exib, use_container_width=True, hide_index=True)
        else:
            st.info("Nenhum alerta enviado registrado no histórico ainda.")

        st.markdown("---")
        st.subheader("👥 Controle de Acessos e Níveis de Permissão")
        st.markdown("Defina o nível de permissão de cada usuário diretamente na tabela abaixo e clique em salvar.")
        
        conn = sqlite3.connect(DB_NAME, timeout=10.0)
        try:
            df_users = pd.read_sql("SELECT id, nome, cpf, empresa, email, celular, status, nivel_permissao FROM usuarios_sistema", conn)
        except Exception:
            df_users = pd.DataFrame()
        conn.close()

        if not df_users.empty:
            if "sel_id_user" not in st.session_state: st.session_state["sel_id_user"] = None
            df_users["_id_banco"] = df_users["id"]
            df_users["Selecionar"] = df_users["_id_banco"] == st.session_state["sel_id_user"]
            df_users_exib = df_users[["Selecionar", "_id_banco", "nome", "cpf", "empresa", "email", "celular", "nivel_permissao", "status"]].rename(columns={
                "nome": "Nome", "cpf": "CPF", "empresa": "Empresa", "email": "E-mail", "celular": "Celular", "nivel_permissao": "Nível de Acesso", "status": "Status"
            })
            df_users_exib = adicionar_numeracao_func(df_users_exib)
            
            edit_users = st.data_editor(
                df_users_exib,
                hide_index=True,
                num_rows="fixed",
                key="edit_users_acesso",
                use_container_width=True,
                column_config={
                    "Selecionar": st.column_config.CheckboxColumn("Selecionar", required=True),
                    "_id_banco": None,
                    "Nº": st.column_config.NumberColumn("Nº", disabled=True),
                    "Nível de Acesso": st.column_config.SelectboxColumn(
                        "Nível de Acesso",
                        options=["Somente Visualizar", "Lançar", "Editar", "Fazer Tudo"],
                        required=True
                    )
                }
            )
            
            curr_u = edit_users[edit_users["Selecionar"] == True]["_id_banco"].tolist()
            new_u = [uid for uid in curr_u if uid != st.session_state["sel_id_user"]]
            if new_u:
                st.session_state["sel_id_user"] = new_u[-1]
                st.rerun()
            elif not curr_u and st.session_state["sel_id_user"] is not None:
                st.session_state["sel_id_user"] = None
                st.rerun()
                
            sel_users = edit_users[edit_users["Selecionar"] == True]
            
            col_salvar_niveis, col_esp = st.columns([1, 1])
            
            if col_salvar_niveis.button("💾 Salvar Alterações de Níveis de Acesso", use_container_width=True):
                conn = sqlite3.connect(DB_NAME, timeout=10.0)
                cursor = conn.cursor()
                for _, row in edit_users.iterrows():
                    u_id = row.get("_id_banco")
                    novo_nivel = row.get("Nível de Acesso")
                    if pd.notna(u_id) and pd.notna(novo_nivel):
                        cursor.execute("UPDATE usuarios_sistema SET nivel_permissao = ? WHERE id = ?", (str(novo_nivel), int(u_id)))
                conn.commit()
                conn.close()
                if "edit_users_acesso" in st.session_state: del st.session_state["edit_users_acesso"]
                st.session_state["sel_id_user"] = None
                st.session_state["msg_sucesso"] = "✅ Operação salva com sucesso!"
                registrar_log_func("Administrador", "Todas", "Atualização de níveis de permissão de usuários")
                st.rerun()
                
            st.markdown("")
            cu1, cu2, cu3 = st.columns(3)
            
            if cu1.button("✅ Aprovar Acesso Selecionado", use_container_width=True, key="btn_aprovar_acesso_adm"):
                if len(sel_users) == 1:
                    uid = int(sel_users.iloc[0]["_id_banco"])
                    conn = sqlite3.connect(DB_NAME, timeout=10.0)
                    conn.execute("UPDATE usuarios_sistema SET status = 'Ativo' WHERE id = ?", (uid,))
                    conn.commit()
                    conn.close()
                    if "edit_users_acesso" in st.session_state: del st.session_state["edit_users_acesso"]
                    st.session_state["sel_id_user"] = None
                    st.session_state["msg_sucesso"] = "✅ Acesso aprovado com sucesso!"
                    registrar_log_func("Administrador", "Todas", f"Aprovou acesso do usuário ID {uid}")
                    st.rerun()
                else:
                    st.warning("⚠️ Selecione apenas um usuário marcando o quadradinho.")
                    
            if cu2.button("🚫 Bloquear Acesso Selecionado", use_container_width=True, key="btn_bloquear_acesso_adm"):
                if len(sel_users) == 1:
                    uid = int(sel_users.iloc[0]["_id_banco"])
                    conn = sqlite3.connect(DB_NAME, timeout=10.0)
                    conn.execute("UPDATE usuarios_sistema SET status = 'Bloqueado' WHERE id = ?", (uid,))
                    conn.commit()
                    conn.close()
                    if "edit_users_acesso" in st.session_state: del st.session_state["edit_users_acesso"]
                    st.session_state["sel_id_user"] = None
                    st.session_state["msg_sucesso"] = "🚫 Acesso bloqueado com sucesso!"
                    registrar_log_func("Administrador", "Todas", f"Bloqueou acesso do usuário ID {uid}")
                    st.rerun()
                else:
                    st.warning("⚠️ Selecione apenas um usuário marcando o quadradinho.")
                    
            if cu3.button("🗑️ Excluir Usuário", use_container_width=True, key="btn_excluir_usuario_adm"):
                if len(sel_users) == 1:
                    uid = int(sel_users.iloc[0]["_id_banco"])
                    conn = sqlite3.connect(DB_NAME, timeout=10.0)
                    conn.execute("DELETE FROM usuarios_sistema WHERE id = ?", (uid,))
                    conn.commit()
                    conn.close()
                    if "edit_users_acesso" in st.session_state: del st.session_state["edit_users_acesso"]
                    st.session_state["sel_id_user"] = None
                    st.session_state["msg_sucesso"] = "🗑️ Usuário excluído com sucesso!"
                    registrar_log_func("Administrador", "Todas", f"Excluiu usuário ID {uid}")
                    st.rerun()
                else:
                    st.warning("⚠️ Selecione apenas um usuário marcando o quadradinho.")
        else:
            st.info("Nenhum usuário cadastrado no sistema.")

        # --- ABAS LIBERADAS POR EMPRESA E FUNCIONÁRIO ---
        st.markdown("---")
        st.subheader("🗂️ Abas Permitidas por Empresa e Funcionário")
        st.markdown("Escolha a **Empresa** e, se quiser, um **Funcionário** com acesso no sistema. Por padrão, **Tudo** vem marcado; desmarque **Tudo** para escolher apenas as abas liberadas.")

        conn_emp = sqlite3.connect(DB_NAME, timeout=10.0)
        empresas_set = set()
        usuarios_por_empresa = {}
        try:
            _rows_u = conn_emp.execute(
                """
                SELECT DISTINCT TRIM(empresa), TRIM(nome), COALESCE(TRIM(cpf), '')
                FROM usuarios_sistema
                WHERE empresa IS NOT NULL AND TRIM(empresa) != ''
                  AND nome IS NOT NULL AND TRIM(nome) != ''
                """
            ).fetchall()
            for _emp, _nome, _cpf in _rows_u:
                empresas_set.add(_emp)
                _key_u = _emp.strip().upper()
                usuarios_por_empresa.setdefault(_key_u, [])
                _rotulo = f"{_nome} (CPF: {_cpf})" if _cpf else _nome
                usuarios_por_empresa[_key_u].append({"nome": _nome, "rotulo": _rotulo})
        except Exception:
            pass

        try:
            _rows_f = conn_emp.execute(
                "SELECT DISTINCT TRIM(empresa) FROM base_funcionarios WHERE empresa IS NOT NULL AND TRIM(empresa) != ''"
            ).fetchall()
            for (_emp,) in _rows_f:
                empresas_set.add(_emp)
        except Exception:
            pass
        conn_emp.close()

        lista_empresas_perm = sorted(empresas_set, key=lambda x: x.lower())

        if lista_empresas_perm:
            c_pe1, c_pe2 = st.columns(2)
            with c_pe1:
                emp_perm_sel = st.selectbox("1. Selecione a empresa", lista_empresas_perm, key="sel_emp_perm_abas")

            lista_usrs_emp = sorted(
                usuarios_por_empresa.get(emp_perm_sel.strip().upper(), []),
                key=lambda item: item["rotulo"].lower(),
            )
            opcoes_alvo = [PADRAO_EMPRESA_LABEL] + [item["rotulo"] for item in lista_usrs_emp]
            mapa_rotulo_nome = {item["rotulo"]: item["nome"] for item in lista_usrs_emp}

            with c_pe2:
                alvo_sel = st.selectbox(
                    "2. Funcionário com acesso (ou Padrão da Empresa)",
                    opcoes_alvo,
                    key=f"sel_alvo_perm_{emp_perm_sel}",
                )

            eh_funcionario = alvo_sel != PADRAO_EMPRESA_LABEL
            nome_func_sel = mapa_rotulo_nome.get(alvo_sel, "")

            if eh_funcionario:
                tem_regra_u, tudo_u, abas_u = _carregar_perm_usuario(DB_NAME, emp_perm_sel, nome_func_sel)
                if tem_regra_u:
                    tudo_salvo, abas_salvas = tudo_u, abas_u
                    st.caption(f"📌 Regra individual ativa para **{nome_func_sel}**.")
                else:
                    tudo_salvo, abas_salvas = _carregar_perm_empresa(DB_NAME, emp_perm_sel)
                    st.caption(f"ℹ️ Sem regra individual ainda — herdando o padrão da empresa **{emp_perm_sel}**.")
                escopo_key = f"{emp_perm_sel}__{nome_func_sel}"
            else:
                tudo_salvo, abas_salvas = _carregar_perm_empresa(DB_NAME, emp_perm_sel)
                st.caption(f"🏢 Configurando o padrão da empresa **{emp_perm_sel}**.")
                escopo_key = f"{emp_perm_sel}__EMPRESA"

            key_tudo = f"chk_perm_tudo_{escopo_key}"
            if key_tudo not in st.session_state:
                st.session_state[key_tudo] = tudo_salvo

            marcado_tudo = st.checkbox("Tudo", key=key_tudo)

            abas_escolhidas = []
            if marcado_tudo:
                abas_escolhidas = list(ABAS_SISTEMA_EMPRESA)
                cols_p = st.columns(3)
                for idx, nome_aba in enumerate(ABAS_SISTEMA_EMPRESA):
                    with cols_p[idx % 3]:
                        st.checkbox(nome_aba, value=True, disabled=True, key=f"chk_perm_all_{escopo_key}_{idx}")
            else:
                cols_p = st.columns(3)
                for idx, nome_aba in enumerate(ABAS_SISTEMA_EMPRESA):
                    key_item = f"chk_perm_aba_{escopo_key}_{idx}"
                    if key_item not in st.session_state:
                        st.session_state[key_item] = nome_aba in abas_salvas
                    with cols_p[idx % 3]:
                        if st.checkbox(nome_aba, key=key_item):
                            abas_escolhidas.append(nome_aba)

            col_b1, col_b2 = st.columns([2, 1] if eh_funcionario else [1, 0.01])
            with col_b1:
                if st.button("💾 Salvar Abas", key=f"btn_salvar_perm_{escopo_key}", use_container_width=True):
                    if eh_funcionario:
                        _salvar_perm_usuario(DB_NAME, emp_perm_sel, nome_func_sel, marcado_tudo, abas_escolhidas)
                        st.session_state["msg_sucesso"] = f"✅ Abas salvas para {nome_func_sel} ({emp_perm_sel})!"
                        registrar_log_func("Administrador", emp_perm_sel, f"Atualizou abas do usuário {nome_func_sel} (Tudo={marcado_tudo})")
                    else:
                        _salvar_perm_empresa(DB_NAME, emp_perm_sel, marcado_tudo, abas_escolhidas)
                        st.session_state["msg_sucesso"] = f"✅ Abas padrão salvas para a empresa {emp_perm_sel}!"
                        registrar_log_func("Administrador", emp_perm_sel, f"Atualizou abas padrão da empresa (Tudo={marcado_tudo})")
                    st.rerun()

            if eh_funcionario:
                with col_b2:
                    if st.button("↩️ Usar Padrão da Empresa", key=f"btn_reset_perm_{escopo_key}", use_container_width=True):
                        _remover_perm_usuario(DB_NAME, emp_perm_sel, nome_func_sel)
                        for k in list(st.session_state.keys()):
                            if k.startswith(f"chk_perm_tudo_{escopo_key}") or k.startswith(f"chk_perm_aba_{escopo_key}"):
                                del st.session_state[k]
                        st.session_state["msg_sucesso"] = f"✅ {nome_func_sel} voltou a usar o padrão da empresa!"
                        registrar_log_func("Administrador", emp_perm_sel, f"Removeu regra individual de {nome_func_sel}")
                        st.rerun()
        else:
            st.info("Nenhuma empresa encontrada nas tabelas de usuários ou funcionários.")

        st.markdown("---")
        st.subheader("➕ Cadastrar ou Restaurar Acesso Puxando da Base de Funcionários")
        st.markdown("Selecione um funcionário já cadastrado no sistema para recriar o acesso dele de forma rápida e com status **Ativo**. (Se deixar a senha em branco, o sistema gerará a padrão `Cassilab@2026`).")

        conn_func = sqlite3.connect(DB_NAME, timeout=10.0)
        try:
            query_func = "SELECT id, funcionario, empresa, cpf FROM base_funcionarios"
            df_func_cad = pd.read_sql(query_func, conn_func)
            df_func_cad["email"] = ""
            df_func_cad["celular"] = ""
        except Exception:
            df_func_cad = pd.DataFrame()
        conn_func.close()

        if not df_func_cad.empty and "funcionario" in df_func_cad.columns:
            df_func_cad = df_func_cad.sort_values(by="funcionario", key=lambda x: x.astype(str).str.lower())
            df_func_cad["rotulo"] = df_func_cad["funcionario"].astype(str) + " (" + df_func_cad["empresa"].astype(str) + " - CPF: " + df_func_cad["cpf"].fillna("N/A").astype(str) + ")"
            lista_funcs_opcoes = df_func_cad["rotulo"].tolist()

            with st.form("form_cad_usuario_via_funcionario"):
                func_selecionado_rotulo = st.selectbox("Selecione o Funcionário", lista_funcs_opcoes)
                
                c_cad5, c_cad6 = st.columns(2)
                m_senha = c_cad5.text_input("Definir Senha de Acesso (Opcional)", type="password", placeholder="Mín. 6 chars, 1 maiúscula, 1 símbolo")
                m_nivel = c_cad6.selectbox("Nível de Permissão", ["Somente Visualizar", "Lançar", "Editar", "Fazer Tudo"])

                btn_salvar_via_func = st.form_submit_button("💾 Gerar/Restaurar Acesso Ativo para o Funcionário", use_container_width=True)

                if btn_salvar_via_func:
                    dados_func = df_func_cad[df_func_cad["rotulo"] == func_selecionado_rotulo].iloc[0]
                    
                    f_nome = str(dados_func["funcionario"])
                    f_empresa = str(dados_func["empresa"])
                    f_cpf = str(dados_func["cpf"]) if pd.notna(dados_func["cpf"]) else ""
                    f_email = ""
                    f_celular = ""

                    if f_cpf:
                        cpf_limpo = "".join([c for c in f_cpf if c.isdigit()])
                        senha_final = m_senha.strip()
                        senha_valida = True
                        mensagem_erro_senha = ""

                        if senha_final:
                            if len(senha_final) < 6:
                                senha_valida = False
                                mensagem_erro_senha = "❌ A senha deve ter pelo menos 6 caracteres."
                            elif not any(c.isupper() for c in senha_final):
                                senha_valida = False
                                mensagem_erro_senha = "❌ A senha deve conter pelo menos uma letra maiúscula."
                            elif not any(not c.isalnum() for c in senha_final):
                                senha_valida = False
                                mensagem_erro_senha = "❌ A senha deve conter pelo menos um símbolo/caractere especial (ex: @, #, $, !, etc.)."
                            elif senha_final in ["123456", "12345", "654321", "111111", "222222", "333333", "444444", "555555", "666666", "777777", "888888", "999999", "000000"]:
                                senha_valida = False
                                mensagem_erro_senha = "❌ A senha não pode ser uma sequência óbvvia (ex: 123456)."
                            elif cpf_limpo and senha_final == cpf_limpo:
                                senha_valida = False
                                mensagem_erro_senha = "❌ A senha não pode ser igual ao número do CPF."
                        else:
                            senha_final = "Cassilab@2026"

                        if not senha_valida:
                            st.error(mensagem_erro_senha)
                        else:
                            conn = sqlite3.connect(DB_NAME, timeout=10.0)
                            cursor = conn.cursor()
                            try:
                                cursor.execute(
                                    """INSERT OR REPLACE INTO usuarios_sistema 
                                       (nome, cpf, empresa, email, celular, senha, status, nivel_permissao) 
                                       VALUES (?, ?, ?, ?, ?, ?, 'Ativo', ?)""",
                                    (
                                        f_nome,
                                        f_cpf,
                                        f_empresa,
                                        f_email,
                                        f_celular,
                                        senha_final,
                                        m_nivel,
                                    ),
                                )
                                conn.commit()
                                conn.close()
                                
                                aviso_extra = f" (Senha padrão gerada: **Cassilab@2026**)" if not m_senha.strip() else ""
                                st.session_state["msg_sucesso"] = f"✅ Acesso ativado com sucesso para {f_nome}!{aviso_extra}"
                                registrar_log_func("Administrador", f_empresa, f"Restaurou/Criou acesso via funcionário para {f_nome}")
                                st.rerun()
                            except Exception as e:
                                conn.close()
                                st.error(f"Erro ao salvar usuário: {e}")
                    else:
                        st.warning("⚠️ O funcionário selecionado precisa ter um CPF válido cadastrado na base.")
        else:
            st.info("ℹ️ Nenhum funcionário cadastrado na base de dados para puxar os dados.")

        st.markdown("---")
        st.subheader("📋 Histórico de Logs e Acessos ao Sistema")
        conn = sqlite3.connect(DB_NAME, timeout=10.0)
        try:
            df_logs = pd.read_sql("SELECT data_hora, usuario, empresa, acao FROM logs_sistema ORDER BY id DESC LIMIT 100", conn)
        except Exception:
            df_logs = pd.DataFrame()
        conn.close()
        
        if not df_logs.empty:
            df_logs_exib = df_logs.rename(columns={"data_hora": "Data / Hora", "usuario": "Nome do Usuário", "empresa": "Empresa", "acao": "Ação / Evento"})
            df_logs_exib = adicionar_numeracao_func(df_logs_exib)
            st.dataframe(df_logs_exib, use_container_width=True, hide_index=True)
        else:
            st.info("Nenhum log registrado até o momento.")

        st.markdown("---")
        st.subheader("💾 Cópia de Segurança (Backup do Banco de Dados)")
        st.write("Faça o download do arquivo completo da base de dados (`.db`) para guardar no seu computador a qualquer momento.")

        caminho_db = DB_NAME if os.path.isabs(DB_NAME) else os.path.abspath(DB_NAME)

        if os.path.exists(caminho_db):
            try:
                conn_chk = sqlite3.connect(caminho_db, timeout=10.0)
                conn_chk.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                conn_chk.close()
            except Exception:
                pass

            with open(caminho_db, "rb") as f:
                bytes_db = f.read()

            st.download_button(
                label="📥 Baixar Banco de Dados Completo (.db)",
                data=bytes_db,
                file_name=f"backup_cassilab_{datetime.now().strftime('%Y-%m-%d_%H-%M')}.db",
                mime="application/octet-stream",
                key="btn_baixar_backup_db_admin",
                use_container_width=True
            )

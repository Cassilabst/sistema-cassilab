import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
import sqlite3
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components


def _buscar_info_ca_cassilab(ca_numero, db_ca_path="cassilab_sst.db"):
    ca_limpo = str(ca_numero or "").strip()
    if not ca_limpo or ca_limpo.lower() in ("nan", "none", ""):
        return {
            "encontrado": False,
            "valido": False,
            "validade": "",
            "status_ca": "⚪ Sem CA",
            "descricao": "",
        }

    if not os.path.exists(db_ca_path):
        return {
            "encontrado": False,
            "valido": False,
            "validade": "",
            "status_ca": "⚠️ Base CA ausente",
            "descricao": "",
        }

    try:
        conn_ca = sqlite3.connect(db_ca_path, timeout=5.0)
        cur_ca = conn_ca.cursor()
        cur_ca.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tabelas = [r[0] for r in cur_ca.fetchall()]

        tabela_alvo = None
        colunas_alvo = []
        for tab in tabelas:
            cur_ca.execute(f"PRAGMA table_info({tab});")
            cols = [col[1] for col in cur_ca.fetchall()]
            if any("ca" in c.lower() for c in cols):
                tabela_alvo = tab
                colunas_alvo = cols
                break

        if not tabela_alvo:
            conn_ca.close()
            return {
                "encontrado": False,
                "valido": False,
                "validade": "",
                "status_ca": "⚠️ Tabela CA não encontrada",
                "descricao": "",
            }

        col_ca = next((c for c in colunas_alvo if c.lower() == "ca"), None) or next(
            (c for c in colunas_alvo if "ca" in c.lower()), None
        )

        query = f"SELECT * FROM {tabela_alvo} WHERE TRIM(CAST({col_ca} AS TEXT)) = ? OR {col_ca} LIKE ? LIMIT 1"
        df_res = pd.read_sql(query, conn_ca, params=(ca_limpo, f"%{ca_limpo}%"))
        conn_ca.close()

        if df_res.empty:
            return {
                "encontrado": False,
                "valido": False,
                "validade": "Não encontrado",
                "status_ca": "⚪ Não encontrado",
                "descricao": "",
            }

        linha = df_res.iloc[0]
        linha_lower = {str(k).lower(): v for k, v in linha.items()}

        validade = ""
        for chave_val in ("validade", "data_validade", "dt_validade", "vencimento"):
            if chave_val in linha_lower and pd.notna(linha_lower[chave_val]):
                validade = str(linha_lower[chave_val]).strip()
                break

        situacao_bruta = ""
        for chave_sit in ("situacao", "status", "situacao_ca"):
            if chave_sit in linha_lower and pd.notna(linha_lower[chave_sit]):
                situacao_bruta = str(linha_lower[chave_sit]).strip()
                break

        descricao = ""
        for chave_desc in ("equipamento", "descricao", "nome_equipamento", "produto"):
            if chave_desc in linha_lower and pd.notna(linha_lower[chave_desc]):
                descricao = str(linha_lower[chave_desc]).strip()
                break

        sit_upper = situacao_bruta.upper()
        if any(p in sit_upper for p in ("VENCIDO", "CANCELADO", "SUSPENSO", "CASSADO", "INATIVO")):
            status_ca = f"🔴 {situacao_bruta.capitalize() if situacao_bruta else 'Irregular'}"
            valido = False
        else:
            status_ca = "🟢 Válido"
            valido = True

        return {
            "encontrado": True,
            "valido": valido,
            "validade": validade or "N/D",
            "status_ca": status_ca,
            "descricao": descricao,
        }
    except Exception:
        return {
            "encontrado": False,
            "valido": False,
            "validade": "Erro",
            "status_ca": "⚠️ Erro na consulta",
            "descricao": "",
        }


def _garantir_colunas_ca_epis(conn):
    for col_sql in (
        "ALTER TABLE epis ADD COLUMN validade_ca TEXT",
        "ALTER TABLE epis ADD COLUMN status_ca TEXT",
        "ALTER TABLE epis ADD COLUMN hash_integridade TEXT",
    ):
        try:
            conn.execute(col_sql)
        except Exception:
            pass
    conn.commit()


def _garantir_tabelas_validacao_epi(conn):
    _garantir_colunas_ca_epis(conn)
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
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS epis_validacoes_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            empresa TEXT NOT NULL,
            funcionario TEXT NOT NULL,
            epi TEXT NOT NULL,
            ca TEXT,
            quantidade INTEGER DEFAULT 1,
            metodo_validacao TEXT NOT NULL,
            motivo_redundancia TEXT,
            evidencia_hash TEXT NOT NULL,
            operador TEXT,
            registrado_em TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _registrar_log_validacao_epi(
    db_name,
    empresa,
    funcionario,
    epi,
    ca,
    quantidade,
    metodo_validacao,
    motivo_redundancia,
    evidencia_payload,
    operador,
    data_hora_br,
):
    evidencia_json = json.dumps(evidencia_payload, ensure_ascii=False, sort_keys=True)
    evidencia_hash = hashlib.sha256(evidencia_json.encode("utf-8")).hexdigest()

    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        _garantir_tabelas_validacao_epi(conn)
        conn.execute(
            """
            INSERT INTO epis_validacoes_log (
                empresa, funcionario, epi, ca, quantidade,
                metodo_validacao, motivo_redundancia, evidencia_hash,
                operador, registrado_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(empresa),
                str(funcionario),
                str(epi),
                str(ca or ""),
                int(quantidade),
                str(metodo_validacao),
                str(motivo_redundancia or ""),
                evidencia_hash,
                str(operador or "Desconhecido"),
                str(data_hora_br),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return evidencia_hash

def renderizar_aba_epis(*args, **kwargs):
    DB_NAME = kwargs.get("DB_NAME") or (
        args[0] if len(args) > 0 else "cassilab_gestao.db"
    )
    is_admin = (
        kwargs.get("is_admin")
        if "is_admin" in kwargs
        else (args[1] if len(args) > 1 else False)
    )
    emp_usuario = kwargs.get("emp_usuario") or (
        args[2] if len(args) > 2 else ""
    )
    pode_lancar = (
        kwargs.get("pode_lancar")
        if "pode_lancar" in kwargs
        else (args[3] if len(args) > 3 else True)
    )
    pode_editar = (
        kwargs.get("pode_editar")
        if "pode_editar" in kwargs
        else (args[4] if len(args) > 4 else True)
    )
    pode_excluir = (
        kwargs.get("pode_excluir")
        if "pode_excluir" in kwargs
        else (args[5] if len(args) > 5 else True)
    )

    get_empresas_func = (
        kwargs.get("get_empresas_func")
        or kwargs.get("get_empresas")
        or (args[6] if len(args) > 6 else lambda: [])
    )
    validar_e_formatar_data_input_func = (
        kwargs.get("validar_e_formatar_data_input_func")
        or kwargs.get("validar_e_formatar_data_input")
        or (args[7] if len(args) > 7 else lambda x: x)
    )
    limpar_status_banco_func = (
        kwargs.get("limpar_status_banco_func")
        or kwargs.get("limpar_status_banco")
        or (args[8] if len(args) > 8 else lambda x: x)
    )
    atualizar_filtro_empresa_func = (
        kwargs.get("atualizar_filtro_empresa_func")
        or kwargs.get("atualizar_filtro_empresa")
        or (args[9] if len(args) > 9 else lambda x: None)
    )
    raw_registrar_log_func = kwargs.get("registrar_log_func") or kwargs.get(
        "registrar_log"
    ) or (args[10] if len(args) > 10 else None)
    formatar_data_br_func = (
        kwargs.get("formatar_data_br_func")
        or kwargs.get("formatar_data_br")
        or (args[11] if len(args) > 11 else lambda x: x)
    )
    raw_formatar_status_visual_func = kwargs.get(
        "formatar_status_visual_func"
    ) or kwargs.get("formatar_status_visual") or (
        args[12] if len(args) > 12 else None
    )
    formatar_colunas_func = (
        kwargs.get("formatar_colunas_func")
        or kwargs.get("formatar_colunas_tabela")
        or (args[13] if len(args) > 13 else lambda df: df)
    )
    adicionar_numeracao_func = (
        kwargs.get("adicionar_numeracao_func")
        or kwargs.get("adicionar_numeracao")
        or (args[14] if len(args) > 14 else lambda df: df)
    )
    reset_epi_selection_func = (
        kwargs.get("reset_epi_selection_func")
        or kwargs.get("reset_epi_selection")
        or (args[15] if len(args) > 15 else lambda: None)
    )
    dialog_editar_epi_func = (
        kwargs.get("dialog_editar_epi_func")
        or kwargs.get("dialog_editar_epi")
        or (args[16] if len(args) > 16 else lambda x: None)
    )

    def registrar_log_func_seguro(*l_args, **l_kwargs):
        if not callable(raw_registrar_log_func):
            return
        try:
            return raw_registrar_log_func(*l_args, **l_kwargs)
        except Exception:
            try:
                if len(l_args) >= 2:
                    return raw_registrar_log_func(l_args[0], l_args[1])
            except Exception:
                pass

    def buscar_logo_empresa(db_name, nome_empresa):
        try:
            conn = sqlite3.connect(db_name, timeout=10.0)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT logo_empresa FROM empresas WHERE nome_empresa = ?",
                (nome_empresa,),
            )
            res = cursor.fetchone()
            conn.close()
            if res and res[0]:
                return f'<img src="{res[0]}" style="max-height: 50px; max-width: 180px; object-fit: contain; display: block;" />'
        except Exception:
            pass
        return '<div style="font-size: 9px; color: #666;">[ Logo da Empresa ]</div>'

    def formatar_status_visual_seguro(val, tipo="epi"):
        if pd.isna(val) or not str(val).strip():
            return "🟢 Entregue"
        v = str(val).strip()
        if "🟢" in v or "🔴" in v or "🟠" in v or "🟡" in v:
            return v
        if callable(raw_formatar_status_visual_func):
            try:
                return raw_formatar_status_visual_func(val, tipo)
            except Exception:
                try:
                    return raw_formatar_status_visual_func(val)
                except Exception:
                    pass
        v_low = v.lower()
        if "devolvido" in v_low:
            return f"🟠 {v}"
        if "substituído" in v_low or "substituido" in v_low:
            return f"🟡 {v}"
        return f"🟢 {v}"

    st.markdown(
        """
        <style>
        [title="Show password text"],
        button[aria-label="Show password text"],
        button[title*="password"],
        .stTextInput input[type="password"] ~ div button {
            display: none !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    fuso_brasil = timezone(timedelta(hours=-3))

    @st.dialog("✏️ Corrigir Lançamento de EPI (Autorização por PIN)")
    def modal_editar_registro_pin(id_registro, empresa_atual):
        st.markdown(
            """
            <style>
            [title="Show password text"], button[aria-label="Show password text"], button[title*="password"], .stTextInput input[type="password"] ~ div button { display: none !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )

        conn = sqlite3.connect(DB_NAME, timeout=10.0)
        df_reg = pd.read_sql("SELECT * FROM epis WHERE id = ?", conn, params=(id_registro,))
        conn.close()

        if df_reg.empty:
            st.error("Registro não encontrado.")
            if st.button("Fechar"):
                st.rerun()
            return

        r_atual = df_reg.iloc[0]
        status_atual = str(r_atual.get("status") or "")
        if "Assinado Eletronicamente" in status_atual or "Biometria" in status_atual or "PIN" in status_atual:
            st.error(
                "🔒 Registro bloqueado para edição: esta entrega já possui assinatura "
                "eletrônica com selo de integridade. Para corrigir, exclua/estorne o "
                "lançamento com autorização por PIN e registre uma nova entrega."
            )
            if st.button("Fechar", key="btn_fechar_bloqueio_edit_epi"):
                st.session_state["modal_edit_epi_id"] = None
                st.rerun()
            return

        func_nome = r_atual["funcionario"]
        epi_atual = r_atual["epi"]
        ca_atual = r_atual["ca"]
        qtd_atual = r_atual["quantidade"]

        st.markdown(f"**Colaborador:** {func_nome}")
        st.markdown("Preencha os novos dados e solicite que o colaborador digite o seu PIN pessoal de 4 dígitos para autorizar a alteração.")

        with st.form("form_edicao_pin_epi"):
            novo_epi = st.text_input("Novo EPI", value=str(epi_atual))
            novo_ca = st.text_input("Novo CA", value=str(ca_atual))
            nova_qtd = st.number_input("Nova Quantidade", min_value=1, value=int(qtd_atual))
            pin_autorizacao = st.text_input("PIN de 4 dígitos do Colaborador", type="password", max_chars=4)

            btn_salvar_alt = st.form_submit_button("💾 Salvar Correção Autorizada", type="primary")
            if btn_salvar_alt:
                conn_p = sqlite3.connect(DB_NAME, timeout=10.0)
                cur_p = conn_p.cursor()
                cur_p.execute("SELECT pin_colaborador FROM base_funcionarios WHERE empresa = ? AND funcionario = ?", (empresa_atual, func_nome))
                res_p = cur_p.fetchone()
                conn_p.close()

                pin_cadastrado = str(res_p[0]).strip() if res_p and res_p[0] is not None else ""

                if not pin_cadastrado or len(pin_cadastrado) != 4:
                    st.error("❌ Este colaborador não possui um PIN de 4 dígitos cadastrado no sistema!")
                elif pin_autorizacao.strip() != pin_cadastrado:
                    st.error("❌ PIN incorreto! A correção não pode ser salva sem a autorização correta do colaborador.")
                else:
                    info_ca_nova = _buscar_info_ca_cassilab(novo_ca.strip())
                    data_hora_br = datetime.now(fuso_brasil).strftime('%d/%m/%Y %H:%M')
                    status_corrigido = f"Corrigido via PIN em {data_hora_br}"
                    conn_upd = sqlite3.connect(DB_NAME, timeout=10.0)
                    _garantir_colunas_ca_epis(conn_upd)
                    conn_upd.execute(
                        "UPDATE epis SET epi = ?, ca = ?, quantidade = ?, status = ?, validade_ca = ?, status_ca = ? WHERE id = ?",
                        (
                            novo_epi.strip(),
                            novo_ca.strip(),
                            int(nova_qtd),
                            status_corrigido,
                            info_ca_nova["validade"],
                            info_ca_nova["status_ca"],
                            id_registro,
                        ),
                    )
                    conn_upd.commit()
                    conn_upd.close()

                    st.success("✅ Correção realizada e autorizada com sucesso!")
                    registrar_log_func_seguro(
                        st.session_state.get("nome_usuario", "Desconhecido"),
                        empresa_atual,
                        f"Corrigiu registro de EPI ID {id_registro} para {func_nome} com autorização por PIN",
                    )
                    st.session_state["modal_edit_epi_id"] = None
                    st.rerun()

    @st.dialog("🗑️ Excluir Lançamento(s) de EPI (Autorização por PIN)")
    def modal_excluir_registros_pin(ids_lista, empresa_atual):
        st.markdown(
            """
            <style>
            [title="Show password text"], button[aria-label="Show password text"], button[title*="password"], .stTextInput input[type="password"] ~ div button { display: none !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )

        conn = sqlite3.connect(DB_NAME, timeout=10.0)
        placeholders = ','.join(['?'] * len(ids_lista))
        df_alvo = pd.read_sql(f"SELECT id, funcionario, epi FROM epis WHERE id IN ({placeholders})", conn, params=tuple(ids_lista))
        conn.close()

        if df_alvo.empty:
            st.error("Registros não encontrados.")
            if st.button("Fechar"):
                st.session_state["modal_del_epi_ids"] = None
                st.rerun()
            return

        funcionarios = df_alvo["funcionario"].unique().tolist()
        st.markdown(f"**Total de registros selecionados:** {len(ids_lista)}")
        st.markdown(f"**Colaborador(es):** {', '.join(str(f) for f in funcionarios)}")
        st.markdown("Para autorizar a exclusão, digite o PIN de 4 dígitos do colaborador:")

        with st.form("form_exclusao_pin_epi"):
            pin_autorizacao = st.text_input("PIN de 4 dígitos", type="password", max_chars=4)
            btn_confirmar_del = st.form_submit_button("🗑️ Confirmar Exclusão Autorizada", type="primary")

            if btn_confirmar_del:
                conn_p = sqlite3.connect(DB_NAME, timeout=10.0)
                cur_p = conn_p.cursor()

                autorizado = False
                colaborador_autorizador = ""
                for func in funcionarios:
                    cur_p.execute("SELECT pin_colaborador FROM base_funcionarios WHERE empresa = ? AND funcionario = ?", (empresa_atual, func))
                    res_p = cur_p.fetchone()
                    pin_cadastrado = str(res_p[0]).strip() if res_p and res_p[0] is not None else ""
                    if pin_cadastrado and len(pin_cadastrado) == 4 and pin_autorizacao.strip() == pin_cadastrado:
                        autorizado = True
                        colaborador_autorizador = func
                        break
                conn_p.close()

                if not autorizado:
                    st.error("❌ PIN incorreto ou colaborador sem PIN cadastrado!")
                else:
                    conn_exc = sqlite3.connect(DB_NAME, timeout=10.0)
                    cursor_exc = conn_exc.cursor()
                    cursor_exc.execute(f"DELETE FROM epis WHERE id IN ({placeholders})", tuple(ids_lista))
                    conn_exc.commit()
                    conn_exc.close()

                    st.session_state["sel_id_epi"] = None
                    st.session_state["modal_del_epi_ids"] = None
                    if "editor_selecao_epis" in st.session_state:
                        del st.session_state["editor_selecao_epis"]

                    st.success(f"✅ {len(ids_lista)} registro(s) excluído(s) com sucesso com autorização de {colaborador_autorizador}!")
                    registrar_log_func_seguro(
                        st.session_state.get("nome_usuario", "Desconhecido"),
                        empresa_atual if empresa_atual != "Todas" else "Geral",
                        f"Excluiu {len(ids_lista)} registros de EPI com autorização por PIN de {colaborador_autorizador}",
                    )
                    st.rerun()

    st.title("🦺 Controle e Ficha de EPIs")

    empresas_cad = get_empresas_func() if callable(get_empresas_func) else []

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
                "🏢 Selecione a Empresa",
                opcoes_emp,
                index=idx_sel,
                key="sel_epi_admin",
            )
            if empresa_selecionada != empresa_global:
                st.session_state["empresa_global"] = empresa_selecionada
    else:
        empresa_selecionada = emp_usuario

    if isinstance(empresa_selecionada, bool) or not empresa_selecionada:
        empresa_selecionada = "Todas"

    st.markdown(
        f"<h3 style='color: #2980b9; margin-top: -10px;'>🏢 Empresa:"
        f" <b>{empresa_selecionada}</b></h3>",
        unsafe_allow_html=True,
    )
    st.markdown("---")

    conn = sqlite3.connect(DB_NAME, timeout=10.0)
    _garantir_colunas_ca_epis(conn)
    df = pd.read_sql("SELECT * FROM epis", conn)

    try:
        df_cad_tipos = pd.read_sql(
            "SELECT empresa, epi, tipo FROM cad_epis", conn
        )
        df_cad_tipos = df_cad_tipos.drop_duplicates(subset=["empresa", "epi"])
    except Exception:
        df_cad_tipos = pd.DataFrame()

    conn.close()

    if not df.empty and "empresa" in df.columns:
        if not df_cad_tipos.empty:
            df["_emp_lower"] = (
                df["empresa"].astype(str).str.strip().str.lower()
            )
            df["_epi_lower"] = df["epi"].astype(str).str.strip().str.lower()

            df_cad_tipos["_emp_lower"] = (
                df_cad_tipos["empresa"].astype(str).str.strip().str.lower()
            )
            df_cad_tipos["_epi_lower"] = (
                df_cad_tipos["epi"].astype(str).str.strip().str.lower()
            )

            df = pd.merge(
                df,
                df_cad_tipos[["_emp_lower", "_epi_lower", "tipo"]],
                on=["_emp_lower", "_epi_lower"],
                how="left",
            )
            df = df.drop(columns=["_emp_lower", "_epi_lower"])

        if "tipo" not in df.columns:
            df["tipo"] = "Diversos"
        else:
            df["tipo"] = df["tipo"].fillna("Diversos")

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

    aba_lista, aba_gestao_ficha = st.tabs(
        ["📋 Lista e Gestão", "➕ Lançamentos e Ficha de EPI"]
    )

    with aba_lista:
        col_tit_lista, col_btn_atualizar_ca = st.columns([3, 2])
        col_tit_lista.markdown("### 📋 Registros de Entrega de EPIs")
        if col_btn_atualizar_ca.button(
            "🔄 Atualizar CAs Já Lançados",
            use_container_width=True,
            key="btn_atualizar_cas_lancados",
        ):
            conn_upd_ca = sqlite3.connect(DB_NAME, timeout=10.0)
            _garantir_colunas_ca_epis(conn_upd_ca)
            if empresa_selecionada == "Todas":
                df_all_epis = pd.read_sql("SELECT id, ca FROM epis", conn_upd_ca)
            else:
                df_all_epis = pd.read_sql(
                    "SELECT id, ca FROM epis WHERE LOWER(TRIM(empresa)) = ?",
                    conn_upd_ca,
                    params=(str(empresa_selecionada).strip().lower(),),
                )

            atualizados_qtd = 0
            for _, row_ep in df_all_epis.iterrows():
                info_ca = _buscar_info_ca_cassilab(row_ep.get("ca"))
                conn_upd_ca.execute(
                    "UPDATE epis SET validade_ca = ?, status_ca = ? WHERE id = ?",
                    (info_ca["validade"], info_ca["status_ca"], int(row_ep["id"])),
                )
                atualizados_qtd += 1
            conn_upd_ca.commit()
            conn_upd_ca.close()
            st.success(f"✅ {atualizados_qtd} lançamento(s) verificado(s) e atualizado(s) com a base de CAs!")
            st.rerun()

        if df.empty:
            st.info("Nenhum registro de EPI encontrado.")
        else:
            tipos_unicos_disponiveis = ["Todos os Tipos"] + sorted(
                [
                    str(t)
                    for t in df["tipo"].dropna().unique().tolist()
                    if str(t).strip()
                ]
            )
            filtro_tipo_entrega = st.selectbox(
                "Filtrar por Tipo de EPI na Listagem",
                tipos_unicos_disponiveis,
                key="filtro_tipo_entrega_lista",
            )

            df_filtrado_tipo = df.copy()
            if filtro_tipo_entrega != "Todos os Tipos":
                df_filtrado_tipo = df_filtrado_tipo[
                    df_filtrado_tipo["tipo"].astype(str).str.strip().str.lower()
                    == str(filtro_tipo_entrega).strip().lower()
                ]

            if df_filtrado_tipo.empty:
                st.info(
                    "ℹ️ Nenhum registro encontrado para este tipo de EPI."
                )
            else:
                df_edit = df_filtrado_tipo.copy()
                df_edit["_id_banco"] = (
                    df_edit["id"]
                    if "id" in df_edit.columns
                    else df_filtrado_tipo.index
                )
                if "id" in df_edit.columns:
                    df_edit = df_edit.drop(columns=["id"])

                if "sel_id_epi" not in st.session_state:
                    st.session_state["sel_id_epi"] = None

                df_edit["Selecionar"] = (
                    df_edit["_id_banco"] == st.session_state["sel_id_epi"]
                )

                cols_epi_ord = [
                    "Selecionar",
                    "_id_banco",
                    "funcionario",
                    "tipo",
                    "epi",
                    "ca",
                    "validade_ca",
                    "status_ca",
                    "data_entrega",
                    "quantidade",
                    "status",
                ]
                df_epi_sel = df_edit[
                    [c for c in cols_epi_ord if c in df_edit.columns]
                ]

                df_fmt = (
                    formatar_colunas_func(df_epi_sel)
                    if callable(formatar_colunas_func)
                    else df_epi_sel
                )
                if "Status" in df_fmt.columns:
                    df_fmt["Status"] = df_fmt["Status"].apply(
                        lambda x: formatar_status_visual_seguro(x, "epi")
                    )
                df_fmt = (
                    adicionar_numeracao_func(df_fmt)
                    if callable(adicionar_numeracao_func)
                    else df_fmt
                )

                edit_df = st.data_editor(
                    df_fmt,
                    hide_index=True,
                    num_rows="fixed",
                    key="editor_selecao_epis",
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
                    },
                )

                linhas_marcadas = edit_df[edit_df["Selecionar"] == True][
                    "_id_banco"
                ].tolist()
                if linhas_marcadas:
                    st.session_state["sel_id_epi"] = int(linhas_marcadas[-1])
                else:
                    st.session_state["sel_id_epi"] = None

                st.write("")
                col_acao1, col_acao2 = st.columns(2)

                if pode_editar:
                    if col_acao1.button(
                        "✏️ Editar Registro Selecionado",
                        use_container_width=True,
                        key="btn_edit_epi",
                    ):
                        if st.session_state.get("sel_id_epi") is not None:
                            st.session_state["modal_edit_epi_id"] = int(
                                st.session_state["sel_id_epi"]
                            )
                            st.rerun()
                        else:
                            st.warning(
                                "⚠️ Selecione um registro marcando o"
                                " quadradinho para editar."
                            )

                if st.session_state.get("modal_edit_epi_id"):
                    id_ed = st.session_state["modal_edit_epi_id"]
                    modal_editar_registro_pin(id_ed, empresa_selecionada)

                if pode_excluir:
                    if col_acao2.button(
                        "🗑️ Excluir Registro(s) Selecionado(s)",
                        use_container_width=True,
                        key="btn_del_epi",
                    ):
                        linhas_para_excluir = edit_df[edit_df["Selecionar"] == True]["_id_banco"].tolist()
                        if linhas_para_excluir:
                            st.session_state["modal_del_epi_ids"] = linhas_para_excluir
                            st.rerun()
                        else:
                            st.warning(
                                "⚠️ Selecione pelo menos um registro marcando o"
                                " quadradinho para excluir."
                            )

                if st.session_state.get("modal_del_epi_ids"):
                    modal_excluir_registros_pin(st.session_state["modal_del_epi_ids"], empresa_selecionada)

    with aba_gestao_ficha:
        st.markdown(
            "### ➕ Registrar Entrega e Gerar Ficha Individual de EPI"
        )

        if empresa_selecionada == "Todas":
            st.warning(
                "⚠️ Selecione uma empresa específica no filtro superior para"
                " realizar lançamentos e gerar fichas."
            )
        else:
            conn = sqlite3.connect(DB_NAME, timeout=10.0)
            _garantir_colunas_ca_epis(conn)

            try:
                conn.execute(
                    "ALTER TABLE base_funcionarios ADD COLUMN armario TEXT"
                )
            except Exception:
                pass
            try:
                conn.execute(
                    "ALTER TABLE base_funcionarios ADD COLUMN calcado TEXT"
                )
            except Exception:
                pass
            conn.commit()

            df_funcs = pd.read_sql(
                "SELECT funcionario, matricula, cargo, setor, data_admissao,"
                " armario, calcado FROM base_funcionarios WHERE empresa = ?",
                conn,
                params=(empresa_selecionada,),
            )
            df_cad_epis = pd.read_sql(
                "SELECT epi, ca FROM cad_epis WHERE empresa = ? ORDER BY epi"
                " ASC",
                conn,
                params=(empresa_selecionada,),
            )
            df_cad_epis = df_cad_epis.drop_duplicates(subset=["epi"])

            df_historico_epi = pd.read_sql(
                "SELECT epi, ca, data_entrega, quantidade, funcionario, status,"
                " hash_integridade FROM epis WHERE empresa = ?",
                conn,
                params=(empresa_selecionada,),
            )
            conn.close()

            lista_f = (
                df_funcs["funcionario"].tolist()
                if not df_funcs.empty
                else []
            )
            lista_epis_cad = (
                df_cad_epis["epi"].tolist() if not df_cad_epis.empty else []
            )
            mapa_ca = (
                dict(zip(df_cad_epis["epi"], df_cad_epis["ca"]))
                if not df_cad_epis.empty
                else {}
            )

            if not lista_f:
                st.info(
                    "ℹ️ Nenhum funcionário cadastrado para esta empresa."
                )
            else:
                if "ultimo_epi_selecionado" not in st.session_state:
                    st.session_state["ultimo_epi_selecionado"] = None
                if "unificado_ca" not in st.session_state:
                    st.session_state["unificado_ca"] = ""

                col_l1, col_l2 = st.columns(2)
                func_escolhido = col_l1.selectbox(
                    "Funcionário", lista_f, key="unificado_func"
                )

                if lista_epis_cad:
                    epi_sel = col_l2.selectbox(
                        "EPI", lista_epis_cad, key="unificado_epi"
                    )

                    if st.session_state["ultimo_epi_selecionado"] != epi_sel:
                        st.session_state["ultimo_epi_selecionado"] = epi_sel
                        st.session_state["unificado_ca"] = str(
                            mapa_ca.get(epi_sel, "")
                        )
                        st.rerun()
                else:
                    epi_sel = col_l2.text_input(
                        "EPI",
                        value="Óculos de Proteção",
                        key="unificado_epi_txt",
                    )

                col_l3, col_l4, col_l5 = st.columns(3)
                ca_in = col_l3.text_input("Número do CA", key="unificado_ca")
                data_ent = col_l4.text_input(
                    "Data de Entrega",
                    value=datetime.now(fuso_brasil).strftime("%d/%m/%Y"),
                    key="unificado_data",
                )
                qtd_in = col_l5.number_input(
                    "Quantidade", min_value=1, value=1, key="unificado_qtd"
                )

                # Busca automática e validação do CA na base cassilab_sst.db
                info_ca_atual = _buscar_info_ca_cassilab(ca_in)

                if info_ca_atual["encontrado"]:
                    if not info_ca_atual["valido"]:
                        st.error(f"⚠️ **Atenção:** CA **{ca_in.strip()}** consta como **{info_ca_atual['status_ca']}**! (Validade Oficial: **{info_ca_atual['validade']}**) - {info_ca_atual['descricao'][:100]}")
                    else:
                        st.success(f"✅ **CA {ca_in.strip()} Válido / Ativo.** (Validade Oficial: **{info_ca_atual['validade']}**) | {info_ca_atual['descricao'][:100]}")
                elif ca_in and ca_in.strip():
                    st.warning(f"ℹ️ CA **{ca_in.strip()}** não encontrado na base de CAs.")

                tipo_assinatura_lanc = st.radio(
                    "🔑 Forma de Validação / Assinatura",
                    [
                        "Biometria (Validação biométrica do dispositivo)",
                        "PIN (Redundância - 4 dígitos do colaborador)",
                        "Física (Assinatura manual na ficha impressa)",
                    ],
                    horizontal=True,
                    key="tipo_ass_lanc_epi",
                )

                pin_informado = ""
                motivo_redundancia = ""
                biometria_token_confirmado = ""

                if "Biometria" in tipo_assinatura_lanc:
                    conn_bio = sqlite3.connect(DB_NAME, timeout=10.0)
                    _garantir_tabelas_validacao_epi(conn_bio)
                    df_bio = pd.read_sql(
                        """
                        SELECT id, credential_id, dispositivo_info, criado_em
                        FROM biometria_colaboradores
                        WHERE empresa = ? AND funcionario = ? AND ativo = 1
                        ORDER BY id DESC LIMIT 1
                        """,
                        conn_bio,
                        params=(empresa_selecionada, func_escolhido),
                    )
                    conn_bio.close()

                    if df_bio.empty:
                        st.warning(
                            "⚠️ Este colaborador ainda não possui biometria cadastrada. "
                            "Você pode cadastrar na aba de Funcionários ou usar a opção **PIN (Redundância)**."
                        )
                    else:
                        cred_id_ativo = str(df_bio.iloc[0]["credential_id"])
                        disp_ativo = str(df_bio.iloc[0]["dispositivo_info"] or "Dispositivo WebAuthn")
                        st.info(
                            f"🖐️ Biometria vinculada encontrada ({disp_ativo}). "
                            "Confirme a leitura biométrica antes de salvar."
                        )

                        webauthn_get_html = f"""
                        <div style="padding: 8px 0;">
                            <button type="button" id="btn_validar_bio"
                                style="background:#0b5ed7;color:#fff;border:none;padding:8px 14px;border-radius:6px;cursor:pointer;font-weight:600;">
                                🔐 Validar Biometria Agora
                            </button>
                            <span id="status_bio_msg" style="margin-left:10px;font-size:13px;"></span>
                        </div>
                        <script>
                        const btnBio = document.getElementById("btn_validar_bio");
                        const msgBio = document.getElementById("status_bio_msg");
                        btnBio.addEventListener("click", async () => {{
                            msgBio.textContent = "Aguardando leitura biométrica...";
                            try {{
                                if (!window.PublicKeyCredential) {{
                                    throw new Error("WebAuthn não suportado neste navegador/contexto.");
                                }}
                                const challenge = new Uint8Array(32);
                                window.crypto.getRandomValues(challenge);
                                const rawIdBytes = Uint8Array.from(atob("{cred_id_ativo}"), c => c.charCodeAt(0));
                                const assertion = await navigator.credentials.get({{
                                    publicKey: {{
                                        challenge: challenge,
                                        allowCredentials: [{{
                                            id: rawIdBytes,
                                            type: "public-key"
                                        }}],
                                        userVerification: "required",
                                        timeout: 60000
                                    }}
                                }});
                                const tokenPayload = btoa(JSON.stringify({{
                                    id: assertion.id,
                                    ts: Date.now()
                                }}));
                                const url = new URL(window.parent.location.href);
                                url.searchParams.set("bio_auth", tokenPayload);
                                window.parent.history.replaceState({{}}, "", url.toString());
                                msgBio.style.color = "green";
                                msgBio.textContent = "✅ Biometria validada! Clique em 'Salvar Entrega de EPI'.";
                            }} catch (err) {{
                                msgBio.style.color = "#c0392b";
                                msgBio.textContent = "❌ Falha na biometria: " + err.message + " (Use PIN como redundância)";
                            }}
                        }});
                        </script>
                        """
                        components.html(webauthn_get_html, height=52)

                        bio_param = st.query_params.get("bio_auth")
                        if bio_param:
                            st.session_state["bio_auth_confirmada"] = str(bio_param)

                        if st.session_state.get("bio_auth_confirmada"):
                            biometria_token_confirmado = st.session_state["bio_auth_confirmada"]
                            st.success("✅ Leitura biométrica confirmada para este lançamento.")

                elif "PIN" in tipo_assinatura_lanc:
                    if st.session_state.get("reset_pin_input", False):
                        st.session_state["pin_lanc_epi_input"] = ""
                        st.session_state["reset_pin_input"] = False

                    motivo_redundancia = st.text_input(
                        "Motivo da Redundância por PIN (ex.: sem leitor / falha na biometria)",
                        key="motivo_red_pin_epi",
                    )
                    pin_informado = st.text_input(
                        "Digite o PIN (4 dígitos) do Colaborador para Confirmar",
                        type="password",
                        max_chars=4,
                        key="pin_lanc_epi_input",
                    )

                if st.button(
                    "Salvar Entrega de EPI",
                    type="primary",
                    key="btn_salvar_epi_unif",
                ):
                    if func_escolhido and epi_sel:
                        mat_f, cargo_f, setor_f, pin_cadastrado, termo_aceito = (
                            "",
                            "",
                            "",
                            "",
                            0,
                        )

                        conn_f = sqlite3.connect(DB_NAME, timeout=10.0)
                        df_f_info = pd.read_sql(
                            "SELECT matricula, cargo, setor, pin_colaborador,"
                            " termo_adesao FROM base_funcionarios WHERE empresa"
                            " = ? AND funcionario = ?",
                            conn_f,
                            params=(empresa_selecionada, func_escolhido),
                        )
                        conn_f.close()

                        if not df_f_info.empty:
                            mat_f = df_f_info.iloc[0].get("matricula", "")
                            cargo_f = df_f_info.iloc[0].get("cargo", "")
                            setor_f = df_f_info.iloc[0].get("setor", "")
                            pin_cadastrado = str(
                                df_f_info.iloc[0].get(
                                    "pin_colaborador", ""
                                )
                            ).strip()
                            termo_aceito = int(
                                df_f_info.iloc[0].get("termo_adesao", 0) or 0
                            )

                        agora_br = datetime.now(fuso_brasil)
                        data_hora_br_str = agora_br.strftime("%d/%m/%Y %H:%M")
                        status_gravacao = "Entregue"
                        metodo_log = "FISICA"
                        evidencia_payload = {
                            "metodo": "FISICA",
                            "empresa": empresa_selecionada,
                            "funcionario": func_escolhido,
                            "matricula": str(mat_f),
                            "epi": epi_sel,
                            "ca": ca_in.strip(),
                            "quantidade": int(qtd_in),
                            "data_hora": data_hora_br_str,
                        }

                        if "Biometria" in tipo_assinatura_lanc:
                            if not termo_aceito:
                                st.error(
                                    "⚠️ O colaborador selecionado ainda não"
                                    " possui o Termo de Adesão ao EPI Eletrônico"
                                    " assinado no cadastro!"
                                )
                                st.stop()
                            if not biometria_token_confirmado:
                                st.error(
                                    "❌ Confirme a leitura biométrica antes de salvar"
                                    " ou utilize a opção **PIN (Redundância)**."
                                )
                                st.stop()
                            metodo_log = "BIOMETRIA"
                            status_gravacao = (
                                "Assinado Eletronicamente via Biometria"
                                f" ({data_hora_br_str})"
                            )
                            evidencia_payload.update(
                                {
                                    "metodo": "BIOMETRIA",
                                    "token_hash": hashlib.sha256(
                                        biometria_token_confirmado.encode("utf-8")
                                    ).hexdigest(),
                                }
                            )

                        elif "PIN" in tipo_assinatura_lanc:
                            if not termo_aceito:
                                st.error(
                                    "⚠️ O colaborador selecionado ainda não"
                                    " possui o Termo de Adesão ao EPI Eletrônico"
                                    " assinado no cadastro!"
                                )
                                st.stop()
                            if (
                                pin_informado.strip() != pin_cadastrado
                                or len(pin_cadastrado) != 4
                            ):
                                st.error(
                                    "❌ PIN incorreto ou colaborador sem PIN"
                                    " de 4 dígitos cadastrado!"
                                )
                                st.stop()
                            metodo_log = "PIN_REDUNDANCIA"
                            status_gravacao = (
                                "Assinado Eletronicamente via PIN (Redundância)"
                                f" ({data_hora_br_str})"
                            )
                            evidencia_payload.update(
                                {
                                    "metodo": "PIN_REDUNDANCIA",
                                    "motivo_redundancia": motivo_redundancia.strip(),
                                    "pin_hash": hashlib.sha256(
                                        pin_informado.strip().encode("utf-8")
                                    ).hexdigest(),
                                }
                            )

                        data_hora_atual_str = f"{validar_e_formatar_data_input_func(data_ent) if callable(validar_e_formatar_data_input_func) else data_ent} {agora_br.strftime('%H:%M')}"

                        evidencia_hash_gerado = _registrar_log_validacao_epi(
                            DB_NAME,
                            empresa_selecionada,
                            func_escolhido,
                            epi_sel,
                            ca_in.strip(),
                            int(qtd_in),
                            metodo_log,
                            motivo_redundancia.strip() if metodo_log == "PIN_REDUNDANCIA" else "",
                            evidencia_payload,
                            st.session_state.get("nome_usuario", "Desconhecido"),
                            data_hora_br_str,
                        )

                        hash_para_ficha = (
                            evidencia_hash_gerado
                            if metodo_log in ("BIOMETRIA", "PIN_REDUNDANCIA")
                            else ""
                        )

                        conn = sqlite3.connect(DB_NAME, timeout=10.0)
                        _garantir_tabelas_validacao_epi(conn)
                        conn.execute(
                            """
                            INSERT INTO epis (empresa, matricula, funcionario, cargo, setor, epi, ca, validade_ca, status_ca, data_entrega, quantidade, status, hash_integridade)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                empresa_selecionada,
                                str(mat_f),
                                func_escolhido,
                                str(cargo_f),
                                str(setor_f),
                                epi_sel,
                                ca_in.strip(),
                                info_ca_atual["validade"],
                                info_ca_atual["status_ca"],
                                data_hora_atual_str,
                                int(qtd_in),
                                status_gravacao,
                                hash_para_ficha,
                            ),
                        )
                        conn.commit()
                        conn.close()

                        if "pin_lanc_epi_input" in st.session_state:
                            st.session_state["reset_pin_input"] = True
                        if "bio_auth_confirmada" in st.session_state:
                            del st.session_state["bio_auth_confirmada"]
                        if "bio_auth" in st.query_params:
                            del st.query_params["bio_auth"]

                        st.success(
                            "✅ Entrega de EPI cadastrada com sucesso!"
                        )
                        registrar_log_func_seguro(
                            st.session_state.get(
                                "nome_usuario", "Desconhecido"
                            ),
                            empresa_selecionada,
                            f"Cadastrou EPI ({epi_sel}) para"
                            f" {func_escolhido} [{status_gravacao}]",
                        )
                        st.rerun()
                    else:
                        st.error("Preencha todos os campos obrigatórios.")

                st.markdown("---")
                st.markdown(
                    "### 📄 Configuração e Geração da Ficha Individual (Paisagem)"
                )

                f_atual = (
                    df_funcs[df_funcs["funcionario"] == func_escolhido].iloc[
                        0
                    ]
                    if not df_funcs.empty
                    else {}
                )
                val_armario_salvo = str(f_atual.get("armario", "") or "")
                val_calcado_salvo = str(f_atual.get("calcado", "") or "")

                col_f_cfg1, col_f_cfg2 = st.columns(2)
                armario_num = col_f_cfg1.text_input(
                    "Armário nº (Opcional para a Ficha)",
                    value=val_armario_salvo,
                    key="ficha_armario",
                )
                calcado_num = col_f_cfg2.text_input(
                    "Calçado nº (Opcional para a Ficha)",
                    value=val_calcado_salvo,
                    key="ficha_calcado",
                )
                logo_ficha_html = buscar_logo_empresa(
                    DB_NAME, empresa_selecionada
                )

                if st.button(
                    "📄 Gerar e Exibir Ficha de EPI do Colaborador Selecionado",
                    type="primary",
                    use_container_width=True,
                    key="btn_gerar_ficha_unif",
                ):
                    if armario_num or calcado_num:
                        conn_up = sqlite3.connect(DB_NAME, timeout=10.0)
                        conn_up.execute(
                            """
                            UPDATE base_funcionarios 
                            SET armario = ?, calcado = ? 
                            WHERE empresa = ? AND funcionario = ?
                            """,
                            (
                                armario_num,
                                calcado_num,
                                empresa_selecionada,
                                func_escolhido,
                            ),
                        )
                        conn_up.commit()
                        conn_up.close()

                    f_dados = df_funcs[
                        df_funcs["funcionario"] == func_escolhido
                    ].iloc[0]
                    cargo_func = f_dados.get("cargo", "")
                    setor_func = f_dados.get("setor", "")
                    admissao_func = f_dados.get("data_admissao", "")
                    if not admissao_func or pd.isna(admissao_func):
                        admissao_func = ""

                    if not df_historico_epi.empty:
                        mask_func = (
                            df_historico_epi["funcionario"]
                            .astype(str)
                            .str.strip()
                            .str.lower()
                            == str(func_escolhido).strip().lower()
                        )
                        if "status" in df_historico_epi.columns:
                            status_lower = df_historico_epi["status"].astype(str).str.lower()
                            mask_func = mask_func & (~status_lower.str.contains("devolvido|substituído|substituido", na=False))
                        historico_func = df_historico_epi[mask_func]
                    else:
                        historico_func = pd.DataFrame()

                    itens_por_pagina = 15
                    total_registros = len(historico_func)
                    total_paginas = max(
                        1, math.ceil(total_registros / itens_por_pagina)
                    )

                    html_paginas_acumulado = ""

                    for pagina_idx in range(total_paginas):
                        inicio_slice = pagina_idx * itens_por_pagina
                        fim_slice = inicio_slice + itens_por_pagina
                        fatia_historico = historico_func.iloc[
                            inicio_slice:fim_slice
                        ]

                        linhas_ficha_html = ""
                        c_reg = 0

                        for _, r_hist in fatia_historico.iterrows():
                            e_nome = str(r_hist.get("epi", ""))
                            e_quant = str(r_hist.get("quantidade", "1"))
                            e_data = str(r_hist.get("data_entrega", ""))
                            e_ca = str(r_hist.get("ca", ""))
                            e_status = str(r_hist.get("status", ""))
                            e_hash = str(r_hist.get("hash_integridade") or "").strip()

                            selo_hash_html = (
                                f"<br><span style='font-size: 6px; color: #444; font-family: monospace;'>"
                                f"SHA256: {e_hash[:20]}...</span>"
                                if e_hash
                                else ""
                            )

                            if "Biometria" in e_status:
                                texto_assinatura_celula = (
                                    "<div style='font-size: 7px; color:"
                                    " #0b2545; line-height: 1.1; font-weight:"
                                    " bold; text-align: center;'>Validado"
                                    f" via Biometria<br>(Validade Jurídica){selo_hash_html}</div>"
                                )
                            elif (
                                "Assinado Eletronicamente" in e_status
                                or "PIN" in e_status
                                or "Corrigido" in e_status
                            ):
                                texto_assinatura_celula = (
                                    "<div style='font-size: 7px; color:"
                                    " #0b2545; line-height: 1.1; font-weight:"
                                    " bold; text-align: center;'>Validado"
                                    f" via PIN<br>(Validade Jurídica){selo_hash_html}</div>"
                                )
                            else:
                                texto_assinatura_celula = ""

                            linhas_ficha_html += "".join([
                                "<tr>",
                                f"<td style='padding: 3px 5px; font-size: 9px; height: 18px;'>{e_nome}</td>",
                                f"<td style='text-align: center; padding: 3px 5px; font-size: 9px; height: 18px;'>{e_quant}</td>",
                                f"<td style='text-align: center; padding: 3px 5px; font-size: 9px; height: 18px;'>{e_data}</td>",
                                f"<td style='text-align: center; padding: 2px 3px; height: 18px; vertical-align: middle;'>{texto_assinatura_celula}</td>",
                                f"<td style='text-align: center; padding: 3px 5px; font-size: 9px; height: 18px;'>{e_ca}</td>",
                                "</tr>"
                            ])
                            c_reg += 1

                        while c_reg < itens_por_pagina:
                            linhas_ficha_html += (
                                "<tr>"
                                "<td style='height: 18px;'></td>"
                                "<td></td><td></td><td></td><td></td>"
                                "</tr>"
                            )
                            c_reg += 1

                        num_pagina_atual = pagina_idx + 1
                        if total_paginas > 1:
                            indicador_pagina = f"<b>Página {num_pagina_atual} de {total_paginas}</b>"
                        else:
                            indicador_pagina = ""

                        html_paginas_acumulado += "".join([
                            "<div class='sheet'>",
                            "<div style='display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #000; padding: 4px 8px;'>",
                            f"<div>{logo_ficha_html}</div>",
                            f"<div style='font-size: 9px; font-weight: bold;'>{indicador_pagina}</div>",
                            "</div>",
                            "<div class='cabecalho-principal-ficha'>",
                            "CONTROLE DE ENTREGA DE EQUIPAMENTO DE PROTEÇÃO INDIVIDUAL - E.P.I.",
                            "</div>",
                            "<table class='tabela-ficha'>",
                            f"<tr><td colspan='3'><b>Empresa:</b> {empresa_selecionada}</td></tr>",
                            "<tr>",
                            f"<td style='width: 52%;'><b>Nome:</b> {func_escolhido}</td>",
                            f"<td style='width: 24%;'><b>Data de admissão:</b> {admissao_func}</td>",
                            "</tr>",
                            "<tr>",
                            f"<td><b>Função:</b> {cargo_func}</td>",
                            f"<td colspan='2'><b>Armário nº:</b> {armario_num}</td>",
                            "</tr>",
                            "<tr>",
                            f"<td><b>Setor:</b> {setor_func}</td>",
                            f"<td colspan='2'><b>Calçado nº:</b> {calcado_num}</td>",
                            "</tr>",
                            "</table>",
                            "<table class='tabela-itens'>",
                            "<thead>",
                            "<tr>",
                            "<th style='width: 44%;'>Tipo de E.P.I.</th>",
                            "<th style='width: 8%;'>Quant.</th>",
                            "<th style='width: 18%;'>Data / Hora da Entrega</th>",
                            "<th style='width: 20%;'>Assinatura do Funcionário</th>",
                            "<th style='width: 10%;'>C.A.</th>",
                            "</tr>",
                            "</thead>",
                            "<tbody>",
                            linhas_ficha_html,
                            "</tbody>",
                            "</table>",
                            "<div class='termo-legal'>",
                            "Declaro, para os devidos fins, que recebi os E.P.I.s acima descritos e me comprometo:<br>",
                            "&nbsp;&nbsp;&bull; Usá-los apenas para a finalidade a que se destinam;<br>",
                            "&nbsp;&nbsp;&bull; Responsabilizar-me por sua guarda e conservação;<br>",
                            "&nbsp;&nbsp;&bull; Comunicar ao empregador qualquer modificação que os tornem impróprios para o uso;<br>",
                            "&nbsp;&nbsp;&bull; Responsabilizar-me pela danificação do E.P.I. devido ao uso inadequado ou fora das atividades a que se destina, bem como pelo seu extravio.<br>",
                            "Declaro ainda estar ciente de que o uso é obrigatório. Sob pena de ser punido conforme Lei nº 6.514, de 22/12/77, artigo 158.<br>",
                            "Declaro, ainda, que recebi treinamento referente ao uso do E.P.I. e as Normas de Segurança do Trabalho.",
                            "</div>",
                            "<div class='assinatura-area' style='padding: 10px 10px; border: 1px solid #000; border-top: none;'>",
                            "<div style='display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px;'>",
                            "<div style='font-size: 9px; color: #333; text-align: left;'>",
                            "<i>Confirmo os termos acima e o recebimento dos equipamentos listados.</i>",
                            "</div>",
                            "<div style='font-size: 9px; text-align: right;'>",
                            "___________, _____ de _________________________ de 20_____",
                            "</div>",
                            "</div>",
                            "<div style='text-align: center; padding-top: 5px;'>",
                            "<div style='display: inline-block; border-top: 1px solid #000; width: 350px; padding-top: 2px; text-align: center;'>",
                            f"<b>{func_escolhido}</b><br>Assinatura do Funcionário",
                            "</div>",
                            "</div>",
                            "</div>",
                            "</div>"
                        ])

                    css_estilos_ficha = "".join([
                        "<style>",
                        "@page { size: A4 landscape !important; margin: 5mm !important; }",
                        "body { font-family: Arial, sans-serif; font-size: 9px; color: #000; margin: 0; padding: 0; background-color: #fff; }",
                        ".sheet { width: 100% !important; max-width: 100% !important; margin: 0 auto 15px auto; box-sizing: border-box; border: 2px solid #000; padding: 4px; background-color: #fff; page-break-after: always; }",
                        ".tabela-ficha { width: 100%; border-collapse: collapse; }",
                        ".tabela-ficha td { border: 1px solid #000; padding: 3px 6px; vertical-align: middle; font-size: 9px; }",
                        ".cabecalho-principal-ficha { text-align: center; font-weight: bold; font-size: 10px; padding: 4px; border-bottom: 2px solid #000; }",
                        ".tabela-itens { width: 100%; border-collapse: collapse; margin-top: -1px; }",
                        ".tabela-itens th, .tabela-itens td { border: 1px solid #000; padding: 3px 5px; font-size: 9px; }",
                        ".tabela-itens th { background-color: #f2f2f2; text-align: center; font-weight: bold; }",
                        ".termo-legal { border: 1px solid #000; border-top: none; padding: 4px 6px; font-size: 7.5px; line-height: 1.15; text-align: justify; }",
                        ".assinatura-area { border: 1px solid #000; border-top: none; padding: 6px; text-align: center; font-size: 9px; }",
                        "@media print { body { -webkit-print-color-adjust: exact; } .no-print { display: none !important; } .sheet { border: 2px solid #000 !important; width: 100% !important; margin: 0 auto !important; page-break-after: always; } }",
                        "</style>"
                    ])

                    html_conteudo_bruto = "".join([
                        "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='UTF-8'>",
                        f"<title>Ficha de EPI - {str(func_escolhido)}</title>",
                        css_estilos_ficha,
                        "</head><body>",
                        html_paginas_acumulado,
                        "</body></html>"
                    ])

                    html_b64_seguro = base64.b64encode(html_conteudo_bruto.encode("utf-8")).decode("utf-8")

                    trecho_botao_impressao = "".join([
                        "<div class='no-print' style='background: #e9ecef; padding: 10px; margin-bottom: 15px; border-radius: 6px; text-align: center;'>",
                        "<button onclick=\"",
                        "var win = window.open('', '_blank');",
                        "var htmlContent = decodeURIComponent(escape(window.atob('" + html_b64_seguro + "')));",
                        "win.document.open();",
                        "win.document.write(htmlContent);",
                        "win.document.close();",
                        "setTimeout(function(){ win.focus(); win.print(); }, 800);",
                        "\" style='background-color: #28a745; color: white; border: none; padding: 10px 20px; font-size: 14px; font-weight: bold; border-radius: 4px; cursor: pointer;'>",
                        "🖨️ IMPRIMIR / SALVAR FICHA DE EPI (A4 PAISAGEM)",
                        "</button>",
                        "<p style='margin: 4px 0 0 0; font-size: 11px; color: #555;'>Clique para abrir a ficha completa direto na janela de impressão em A4 Paisagem.</p>",
                        "</div>"
                    ])

                    html_ficha = "".join([
                        "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='UTF-8'>",
                        css_estilos_ficha,
                        "</head><body>",
                        trecho_botao_impressao,
                        html_paginas_acumulado,
                        "</body></html>"
                    ])

                    components.html(html_ficha, height=850, scrolling=True)

    st.markdown("---")
    st.subheader("📋 Histórico de Entregas Cadastradas")
    conn = sqlite3.connect(DB_NAME, timeout=10.0)
    _garantir_colunas_ca_epis(conn)
    df_hist = pd.read_sql(
        "SELECT * FROM epis WHERE empresa = ? ORDER BY id DESC",
        conn,
        params=(empresa_selecionada,),
    )
    conn.close()

    if not df_hist.empty:
        if "id" in df_hist.columns:
            df_hist = df_hist.drop(columns=["id"])

        df_hist["_id_banco"] = df_hist.index
        if "Selecionar" not in df_hist.columns:
            df_hist.insert(0, "Selecionar", False)

        df_hist_exib = adicionar_numeracao_func(formatar_colunas_func(df_hist))
        st.dataframe(df_hist_exib, use_container_width=True, hide_index=True)
    else:
        st.info("Nenhuma entrega registrada para esta empresa.")

    st.markdown("---")
    with st.expander("🔐 Trilha de Auditoria e Logs de Assinatura (NR-06 / LGPD)", expanded=False):
        try:
            conn_log = sqlite3.connect(DB_NAME, timeout=10.0)
            _garantir_tabelas_validacao_epi(conn_log)
            if empresa_selecionada == "Todas":
                df_logs_epi = pd.read_sql(
                    """
                    SELECT registrado_em, empresa, funcionario, epi, ca, quantidade,
                           metodo_validacao, motivo_redundancia, evidencia_hash, operador
                    FROM epis_validacoes_log
                    ORDER BY id DESC
                    """,
                    conn_log,
                )
            else:
                df_logs_epi = pd.read_sql(
                    """
                    SELECT registrado_em, empresa, funcionario, epi, ca, quantidade,
                           metodo_validacao, motivo_redundancia, evidencia_hash, operador
                    FROM epis_validacoes_log
                    WHERE LOWER(TRIM(empresa)) = ?
                    ORDER BY id DESC
                    """,
                    conn_log,
                    params=(str(empresa_selecionada).strip().lower(),),
                )
            conn_log.close()

            if df_logs_epi.empty:
                st.info("Nenhum log de assinatura eletrônica registrado ainda para este filtro.")
            else:
                st.dataframe(df_logs_epi, use_container_width=True, hide_index=True)

                logo_auditoria = (
                    buscar_logo_empresa(DB_NAME, empresa_selecionada)
                    if empresa_selecionada != "Todas"
                    else ""
                )
                data_emissao_aud = datetime.now(fuso_brasil).strftime("%d/%m/%Y %H:%M")

                linhas_log_html = ""
                for _, r_log in df_logs_epi.iterrows():
                    linhas_log_html += (
                        "<tr>"
                        f"<td>{r_log.get('registrado_em', '')}</td>"
                        f"<td>{r_log.get('funcionario', '')}</td>"
                        f"<td>{r_log.get('epi', '')}</td>"
                        f"<td style='text-align:center;'>{r_log.get('ca', '')}</td>"
                        f"<td style='text-align:center;'>{r_log.get('quantidade', '')}</td>"
                        f"<td style='text-align:center;'><b>{r_log.get('metodo_validacao', '')}</b></td>"
                        f"<td>{r_log.get('motivo_redundancia', '')}</td>"
                        f"<td style='font-family:monospace; font-size:7px; word-break:break-all;'>{r_log.get('evidencia_hash', '')}</td>"
                        f"<td>{r_log.get('operador', '')}</td>"
                        "</tr>"
                    )

                html_auditoria_bruto = f"""
                <!DOCTYPE html>
                <html lang="pt-BR">
                <head>
                <meta charset="UTF-8">
                <title>Relatório de Auditoria de Assinaturas de EPI - {empresa_selecionada}</title>
                <style>
                    @page {{ size: A4 landscape; margin: 8mm; }}
                    body {{ font-family: Arial, sans-serif; font-size: 9px; color: #111; }}
                    .cabecalho {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #000; padding-bottom: 6px; margin-bottom: 8px; }}
                    table {{ width: 100%; border-collapse: collapse; }}
                    th, td {{ border: 1px solid #333; padding: 4px 5px; font-size: 8px; vertical-align: middle; }}
                    th {{ background-color: #f0f2f5; font-weight: bold; text-align: center; }}
                    .rodape {{ margin-top: 10px; font-size: 8px; color: #444; border-top: 1px solid #999; padding-top: 5px; }}
                </style>
                </head>
                <body>
                    <div class="cabecalho">
                        <div>{logo_auditoria}</div>
                        <div style="text-align:center;">
                            <div style="font-size:12px; font-weight:bold;">RELATÓRIO DE AUDITORIA — ASSINATURAS ELETRÔNICAS DE EPI</div>
                            <div style="font-size:9px;">Empresa: <b>{empresa_selecionada}</b> | Emitido em: {data_emissao_aud}</div>
                        </div>
                        <div style="font-size:8px; text-align:right;">NR-01 / NR-06<br>Lei nº 14.063/2020</div>
                    </div>
                    <table>
                        <thead>
                            <tr>
                                <th style="width:10%;">Data / Hora</th>
                                <th style="width:15%;">Colaborador</th>
                                <th style="width:15%;">EPI</th>
                                <th style="width:6%;">CA</th>
                                <th style="width:4%;">Qtd</th>
                                <th style="width:10%;">Validação</th>
                                <th style="width:12%;">Motivo Redundância</th>
                                <th style="width:19%;">Hash de Integridade (SHA-256)</th>
                                <th style="width:9%;">Operador</th>
                            </tr>
                        </thead>
                        <tbody>
                            {linhas_log_html}
                        </tbody>
                    </table>
                    <div class="rodape">
                        Documento gerado eletronicamente pelo Sistema de Gestão de SST (Cassilab & Ízitus). Os hashes SHA-256 acima comprovam a autenticidade e a integridade imutável dos registros de entrega e validação de EPIs conforme NR-06 e Lei nº 14.063/2020.
                    </div>
                </body>
                </html>
                """

                b64_auditoria = base64.b64encode(html_auditoria_bruto.encode("utf-8")).decode("utf-8")
                components.html(
                    f"""
                    <button onclick="
                        var win = window.open('', '_blank');
                        var htmlContent = decodeURIComponent(escape(window.atob('{b64_auditoria}')));
                        win.document.open();
                        win.document.write(htmlContent);
                        win.document.close();
                        setTimeout(function(){{ win.focus(); win.print(); }}, 600);
                    " style="background-color:#0b5ed7; color:white; border:none; padding:9px 18px; font-size:13px; font-weight:bold; border-radius:5px; cursor:pointer;">
                        🖨️ GERAR / SALVAR RELATÓRIO DE AUDITORIA EM PDF (A4 PAISAGEM)
                    </button>
                    """,
                    height=48,
                )
        except Exception as e_log:
            st.warning(f"Não foi possível carregar os logs no momento: {e_log}")

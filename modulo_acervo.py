import base64
import io
import os
import re
import sqlite3
import smtplib
import zipfile
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import gc


PASTAS_ACERVO = {
    "Segurança do Trabalho": [
        "PGR",
        "PCMSO",
        "APR",
        "Ordem de Serviço (OS)",
        "Plano de Ação SST",
        "Outro",
    ],
    "Prevenção de Incêndios": [
        "AVCB / CLCB",
        "Laudo / Projeto de Incêndio",
        "Inspeção de Extintores e Hidrantes",
        "Plano de Emergência",
        "Outro",
    ],
    "Laudos Ocupacionais": [
        "LTCAT",
        "LP (Periculosidade)",
        "LI (Insalubridade)",
        "Laudo de Ruído / Agentes Físicos",
        "Avaliação Ambiental / Química",
        "Outro",
    ],
    "Ergonomia": [
        "AET (Análise Ergonômica do Trabalho)",
        "Avaliação Ergonômica Preliminar / Postos",
        "Outro",
    ],
    "CIPA": [
        "Edital / Eleição / Posse",
        "Atas de Reunião",
        "Calendário Anual / Plano de Trabalho",
        "SIPAT / Treinamento CIPA",
        "Outro",
    ],
    "Acidentes e Ocorrências": [
        "Relatório de Investigação de Acidente",
        "Análise de Incidente / Quase Acidente",
        "Plano de Correção / Ação",
        "Outro",
    ],
}


def _obter_pasta_base_acervo() -> str:
    if os.path.isdir("/data"):
        base = "/data/acervo_sst"
    else:
        base = os.path.join(os.getcwd(), "acervo_sst")
    os.makedirs(base, exist_ok=True)
    return base

def _ordenar_por_versao_desc(df_in: pd.DataFrame) -> pd.DataFrame:
    if df_in is None or df_in.empty:
        return df_in

    def _num_ver(val) -> int:
        m = re.search(r"v?\s*(\d+)", str(val or ""), flags=re.IGNORECASE)
        return int(m.group(1)) if m else 0

    aux = df_in.copy()
    aux["_ver_num"] = aux["versao"].apply(_num_ver)
    aux["_id_num"] = pd.to_numeric(aux["id"], errors="coerce").fillna(0)
    aux = aux.sort_values(
        by=["_ver_num", "_id_num"],
        ascending=[False, False],
        kind="mergesort",
    )
    return aux.drop(columns=["_ver_num", "_id_num"])

def _ordenar_por_tipo_e_versao_desc(df_in: pd.DataFrame) -> pd.DataFrame:
    if df_in is None or df_in.empty:
        return df_in

    def _num_ver(val) -> int:
        m = re.search(r"v?\s*(\d+)", str(val or ""), flags=re.IGNORECASE)
        return int(m.group(1)) if m else 0

    aux = df_in.copy()
    aux["_tipo_ord"] = aux["tipo_documento"].fillna(aux["titulo"]).astype(str).str.strip().str.lower()
    aux["_ver_num"] = aux["versao"].apply(_num_ver)
    aux["_id_num"] = pd.to_numeric(aux["id"], errors="coerce").fillna(0)
    aux = aux.sort_values(
        by=["_tipo_ord", "_ver_num", "_id_num"],
        ascending=[True, False, False],
        kind="mergesort",
    )
    return aux.drop(columns=["_tipo_ord", "_ver_num", "_id_num"])

def _sanitizar_nome_arquivo(texto: str) -> str:
    limpo = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(texto or "").strip())
    limpo = re.sub(r"_+", "_", limpo).strip("_")
    return limpo or "documento"


def _validar_pdf(uploaded_file) -> tuple[bool, bytes, str]:
    if uploaded_file is None:
        return False, b"", "Selecione um arquivo PDF."

    nome = str(uploaded_file.name or "").lower().strip()
    if not nome.endswith(".pdf"):
        return False, b"", "Apenas arquivos no formato PDF (.pdf) são permitidos."

    conteudo = uploaded_file.getvalue() or b""
    if not conteudo:
        return False, b"", "O arquivo PDF está vazio."

    if not conteudo.startswith(b"%PDF-"):
        return False, b"", "O arquivo não é um PDF válido (cabeçalho %PDF- ausente)."

    return True, conteudo, ""


def _garantir_tabela_acervo(db_name: str) -> None:
    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS acervo_documentos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                empresa TEXT NOT NULL,
                pasta TEXT NOT NULL,
                tipo_documento TEXT NOT NULL,
                titulo TEXT NOT NULL,
                versao TEXT NOT NULL DEFAULT 'v1',
                status_vigencia TEXT NOT NULL DEFAULT 'Vigente',
                data_emissao TEXT,
                data_validade TEXT,
                observacoes TEXT,
                nome_original TEXT NOT NULL,
                caminho_arquivo TEXT NOT NULL,
                tamanho_bytes INTEGER DEFAULT 0,
                aviso_enviado TEXT DEFAULT 'Não',
                destinatarios_aviso TEXT DEFAULT '',
                data_aviso TEXT DEFAULT '',
                enviado_por TEXT DEFAULT '',
                data_upload TEXT NOT NULL
            )
            """
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_acervo_empresa_pasta ON acervo_documentos (empresa, pasta)"
        )
        conn.commit()
    finally:
        conn.close()


def _listar_empresas_disponiveis(db_name: str, is_admin: bool, emp_usuario: str) -> list[str]:
    if not is_admin:
        emp = str(emp_usuario or "").strip()
        return [emp] if emp else []

    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        cur = conn.cursor()
        nomes = set()
        for tabela, coluna in [("empresas", "nome_empresa"), ("base_funcionarios", "empresa")]:
            try:
                cur.execute(f"SELECT DISTINCT {coluna} FROM {tabela} WHERE {coluna} IS NOT NULL AND TRIM({coluna}) != ''")
                for (val,) in cur.fetchall():
                    if val and str(val).strip().lower() not in ("todas", "todas as empresas", "geral"):
                        nomes.add(str(val).strip())
            except Exception:
                continue
        return sorted(nomes, key=lambda s: s.lower())
    finally:
        conn.close()


def _proxima_versao(db_name: str, empresa: str, pasta: str, tipo_doc: str) -> str:
    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT versao FROM acervo_documentos
            WHERE LOWER(TRIM(empresa)) = LOWER(TRIM(?))
              AND LOWER(TRIM(pasta)) = LOWER(TRIM(?))
              AND LOWER(TRIM(tipo_documento)) = LOWER(TRIM(?))
            """,
            (empresa, pasta, tipo_doc),
        )
        maior = 0
        for (v,) in cur.fetchall():
            m = re.search(r"(\d+)", str(v or ""))
            if m:
                maior = max(maior, int(m.group(1)))
        return f"v{maior + 1}"
    finally:
        conn.close()


def _buscar_emails_empresa(db_name: str, empresa: str) -> list[dict]:
    """Busca usuários cadastrados vinculados à empresa em usuarios_sistema, com fallback em empresas."""
    emails_encontrados = []
    vistos = set()

    def _add(nome: str, email: str, origem: str):
        em = str(email or "").strip()
        if "@" in em and "." in em.split("@")[-1]:
            chave = em.lower()
            if chave not in vistos:
                vistos.add(chave)
                emails_encontrados.append({
                    "nome": str(nome or "Cliente").strip() or "Cliente",
                    "email": em,
                    "origem": origem,
                })

    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        cur = conn.cursor()
        try:
            cur.execute("PRAGMA table_info(usuarios_sistema)")
            cols_info = cur.fetchall()
            cols_nomes = [c[1] for c in cols_info]
            cols_lower = {c[1].lower(): c[1] for c in cols_info}

            if "empresa" in cols_lower:
                col_emp = cols_lower["empresa"]
                col_nome = cols_lower.get("nome_usuario") or cols_lower.get("nome") or cols_lower.get("usuario")
                candidatos_email = [
                    cols_lower[k]
                    for k in ("email", "e_mail", "email_usuario", "usuario", "login")
                    if k in cols_lower
                ]
                selecao = [col_emp]
                if col_nome:
                    selecao.append(col_nome)
                for ce in candidatos_email:
                    if ce not in selecao:
                        selecao.append(ce)

                cur.execute(
                    f"SELECT {', '.join(selecao)} FROM usuarios_sistema WHERE LOWER(TRIM({col_emp})) = LOWER(TRIM(?))",
                    (empresa,),
                )
                for row in cur.fetchall():
                    mapa = dict(zip(selecao, row))
                    nome_u = mapa.get(col_nome, "Cliente") if col_nome else "Cliente"
                    for ce in candidatos_email:
                        _add(nome_u, mapa.get(ce, ""), "usuarios_sistema")
        except Exception:
            pass

        if not emails_encontrados:
            try:
                cur.execute(
                    "SELECT responsavel, email FROM empresas WHERE LOWER(TRIM(nome_empresa)) = LOWER(TRIM(?))",
                    (empresa,),
                )
                for resp, em in cur.fetchall():
                    _add(resp or empresa, em, "empresas")
            except Exception:
                pass
    finally:
        conn.close()

    return emails_encontrados


def _obter_config_smtp() -> dict:
    cfg = {}
    try:
        if "smtp" in st.secrets:
            for k, v in st.secrets["smtp"].items():
                cfg[k.lower()] = v
    except Exception:
        pass

    for env_key, cfg_key in [
        ("SMTP_HOST", "host"),
        ("SMTP_PORT", "port"),
        ("SMTP_USER", "user"),
        ("SMTP_PASSWORD", "password"),
        ("SMTP_FROM", "sender"),
        ("URL_SISTEMA", "url_sistema"),
        ("APP_URL", "url_sistema"),
    ]:
        val = os.getenv(env_key)
        if val:
            cfg[cfg_key] = val

    if not cfg.get("port"):
        cfg["port"] = 587
    else:
        cfg["port"] = int(cfg["port"])

    if not cfg.get("sender") and cfg.get("user"):
        cfg["sender"] = cfg["user"]

    if not cfg.get("url_sistema"):
        cfg["url_sistema"] = "https://cassilab.com.br"

    return cfg


def _enviar_aviso_email(
    destinatario_nome: str,
    destinatario_email: str,
    empresa: str,
    pasta: str,
    tipo_doc: str,
    titulo: str,
    versao: str,
    status_vigencia: str,
    data_emissao: str,
) -> tuple[bool, str]:
    smtp_cfg = _obter_config_smtp()
    host = smtp_cfg.get("host")
    user = smtp_cfg.get("user")
    password = smtp_cfg.get("password")
    sender = smtp_cfg.get("sender") or user
    port = smtp_cfg.get("port", 587)
    url_sistema = smtp_cfg.get("url_sistema", "https://cassilab.com.br")

    if not host or not user or not password or not sender:
        return False, "SMTP não configurado (defina SMTP_HOST, SMTP_USER, SMTP_PASSWORD e SMTP_FROM)."

    assunto = "Nova Documento/versão inserida nos documentos relativos a Saúde e Segurança do Trabalho no Sistema de Gestão em SST Cassilab & Izitus"

    texto_plano = (
        f"Olá, {destinatario_nome}!\n\n"
        f"Nova Documento/versão inserida nos documentos relativos a Saúde e Segurança do Trabalho "
        f"no Sistema de Gestão em SST Cassilab & Izitus para a empresa {empresa}.\n\n"
        f"Pasta: {pasta}\n"
        f"Tipo / Documento: {tipo_doc} - {titulo}\n"
        f"Versão / Situação: {versao} ({status_vigencia})\n"
        f"Data de emissão: {data_emissao}\n\n"
        f"Para consultar o novo documento, acesse o Sistema de Gestão da Cassilab & Izitus:\n"
        f"Clique aqui para verificar: {url_sistema}\n\n"
        f"Atenciosamente,\n"
        f"Cassilab & Izitus"
    )

    html_corpo = f"""
    <html>
      <body style="font-family: Arial, sans-serif; color: #222; line-height: 1.5;">
        <p>Olá, <strong>{destinatario_nome}</strong>,</p>
        <p>
          <strong>Nova Documento/versão inserida nos documentos relativos a Saúde e Segurança do Trabalho</strong>
          no <strong>Sistema de Gestão em SST Cassilab &amp; Izitus</strong> para a empresa <strong>{empresa}</strong>.
        </p>
        <ul>
          <li><strong>Pasta:</strong> {pasta}</li>
          <li><strong>Tipo / Documento:</strong> {tipo_doc} — {titulo}</li>
          <li><strong>Versão / Situação:</strong> {versao} ({status_vigencia})</li>
          <li><strong>Data de emissão:</strong> {data_emissao}</li>
        </ul>
        <p>
          Para consultar o novo documento, acesse o <strong>Sistema de Gestão da Cassilab &amp; Izitus</strong>:
        </p>
        <p style="margin: 18px 0;">
          <a href="{url_sistema}" style="background-color: #1b365d; color: #ffffff; padding: 10px 18px; text-decoration: none; border-radius: 5px; font-weight: bold;">
            Clique aqui para verificar
          </a>
        </p>
        <p style="font-size: 12px; color: #666;">
          Caso o botão não abra, acesse: {url_sistema}
        </p>
        <p>Atenciosamente,<br><strong>Cassilab &amp; Izitus</strong></p>
      </body>
    </html>
    """

    msg = MIMEMultipart("alternative")
    msg["Subject"] = assunto
    msg["From"] = sender
    msg["To"] = destinatario_email
    msg.attach(MIMEText(texto_plano, "plain", "utf-8"))
    msg.attach(MIMEText(html_corpo, "html", "utf-8"))

    try:
        with smtplib.SMTP(host, int(port), timeout=15) as server:
            server.ehlo()
            if int(port) in (587, 25):
                try:
                    server.starttls()
                    server.ehlo()
                except Exception:
                    pass
            server.login(user, password)
            server.sendmail(sender, [destinatario_email], msg.as_string())
        return True, "Enviado"
    except Exception as e:
        return False, str(e)

import gc


def _gerar_zip_documentos(df_docs_in: pd.DataFrame, nome_base: str = "acervo") -> tuple[bytes, int]:
    nomes_usados: set[str] = set()
    arquivos_incluidos = 0

    if df_docs_in is None or df_docs_in.empty:
        return b"", 0

    buffer_zip = io.BytesIO()
    try:
        with zipfile.ZipFile(buffer_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for row in df_docs_in.itertuples(index=False):
                caminho = str(getattr(row, "caminho_arquivo", "") or "").strip()
                if not caminho or not os.path.exists(caminho):
                    continue

                pasta = _sanitizar_nome_arquivo(str(getattr(row, "pasta", "") or "Geral"))
                titulo = _sanitizar_nome_arquivo(str(getattr(row, "titulo", "") or "documento"))
                versao = _sanitizar_nome_arquivo(str(getattr(row, "versao", "") or "v1"))
                nome_orig = str(getattr(row, "nome_original", "") or "").strip()

                if nome_orig:
                    nome_limpo = _sanitizar_nome_arquivo(os.path.splitext(nome_orig)[0])
                    ext = os.path.splitext(nome_orig)[1].lower() or ".pdf"
                    if ext != ".pdf":
                        ext = ".pdf"
                    nome_arq = f"{titulo}_{versao}_{nome_limpo}{ext}"
                else:
                    nome_arq = f"{titulo}_{versao}.pdf"

                caminho_zip = f"{pasta}/{nome_arq}"
                while caminho_zip in nomes_usados:
                    base_sem_ext, ext_arq = os.path.splitext(caminho_zip)
                    caminho_zip = f"{base_sem_ext}_dup{ext_arq}"

                nomes_usados.add(caminho_zip)
                zf.write(caminho, arcname=caminho_zip)
                arquivos_incluidos += 1

        dados_zip = buffer_zip.getvalue()
    finally:
        buffer_zip.close()
        gc.collect()

    return dados_zip, arquivos_incluidos

def _exibir_preview_pdf(caminho_arquivo: str, titulo: str, chave_sufixo: str = "") -> None:
    if not caminho_arquivo or not os.path.exists(caminho_arquivo):
        st.warning("Arquivo PDF não encontrado no servidor.")
        return

    try:
        with open(caminho_arquivo, "rb") as f:
            pdf_bytes = f.read()
    except Exception as e:
        st.error(f"Não foi possível ler o PDF: {e}")
        return

    st.caption(f"Pré-visualização do documento: **{titulo}**")

    # 1) Tenta st.pdf nativo (se a versão do Streamlit suportar)
    if hasattr(st, "pdf"):
        try:
            st.pdf(pdf_bytes, height=560)
            return
        except Exception:
            pass

    # 2) Renderiza as páginas do PDF como imagem para ler na tela sem bloqueio do navegador
    try:
        import pypdfium2 as pdfium

        pdf_doc = pdfium.PdfDocument(pdf_bytes)
        total_paginas = len(pdf_doc)

        sufixo = _sanitizar_nome_arquivo(chave_sufixo) if chave_sufixo else _sanitizar_nome_arquivo(caminho_arquivo)
        max_ver = st.number_input(
            "Páginas exibidas na prévia",
            min_value=1,
            max_value=max(1, total_paginas),
            value=min(5, total_paginas),
            step=1,
            key=f"qtd_pag_prev_{sufixo}",
        )

        st.caption(f"Total de páginas no PDF: {total_paginas} | Exibindo até a página {int(max_ver)}")

        for idx in range(int(max_ver)):
            pagina = pdf_doc[idx]
            bitmap = pagina.render(scale=1.35)
            pil_img = bitmap.to_pil()
            st.image(pil_img, caption=f"Página {idx + 1} de {total_paginas}", use_container_width=True)

        pdf_doc.close()
        return

    except ImportError:
        st.warning(
            "Para exibir as páginas do PDF direto na tela, instale `pypdfium2` no ambiente (`pip install pypdfium2`)."
        )
    except Exception as e:
        st.warning(f"Não foi possível renderizar a prévia na tela: {e}")

    # Fallback final caso falhe a renderização em imagem
    nome_arq = _sanitizar_nome_arquivo(os.path.basename(caminho_arquivo) or titulo or "documento.pdf")
    if not nome_arq.lower().endswith(".pdf"):
        nome_arq += ".pdf"

    st.download_button(
        label="⬇️ Baixar PDF",
        data=pdf_bytes,
        file_name=nome_arq,
        mime="application/pdf",
        key=f"dl_pdf_fallback_{sufixo}",
    )

def _renderizar_card_documento(row: pd.Series, is_admin: bool, db_name: str, registrar_log_func=None) -> None:
    doc_id = int(row["id"])
    empresa = str(row["empresa"])
    pasta = str(row["pasta"])
    tipo_doc = str(row["tipo_documento"])
    titulo = str(row["titulo"])
    versao = str(row["versao"])
    status_vig = str(row["status_vigencia"])
    dt_emissao = str(row.get("data_emissao") or "—")
    dt_validade = str(row.get("data_validade") or "").strip()
    obs = str(row.get("observacoes") or "").strip()
    caminho = str(row["caminho_arquivo"])
    nome_orig = str(row["nome_original"] or f"{titulo}.pdf")
    aviso_env = str(row.get("aviso_enviado") or "Não")

    badge_vig = "🟢 Vigente" if status_vig.lower() == "vigente" else "🗂️ Histórico (20 anos)"
    info_val = f" | Validade: **{dt_validade}**" if dt_validade else ""
    info_aviso = f" | Aviso: **{aviso_env}**" if is_admin else ""

    with st.container(border=True):
        c1, c2 = st.columns([0.74, 0.26])
        with c1:
            st.markdown(f"**{titulo}** — `{tipo_doc}` • `{versao}` • {badge_vig}")
            st.caption(
                f"Empresa: **{empresa}** | Pasta: **{pasta}** | Emissão: **{dt_emissao}**{info_val}{info_aviso}"
            )
            if obs:
                st.write(obs)

        with c2:
            if os.path.exists(caminho):
                with open(caminho, "rb") as f:
                    dados_pdf = f.read()
                nome_download = (
                    nome_orig
                    if nome_orig.lower().endswith(".pdf")
                    else f"{_sanitizar_nome_arquivo(titulo)}_{versao}.pdf"
                )
                st.download_button(
                    label="📥 Baixar PDF",
                    data=dados_pdf,
                    file_name=nome_download,
                    mime="application/pdf",
                    key=f"dl_acervo_{doc_id}",
                    use_container_width=True,
                )
            else:
                st.error("Arquivo ausente no disco")

            aberto_neste = st.session_state.get("acervo_preview_id") == doc_id
            rotulo_btn = "🔼 Fechar Visualização" if aberto_neste else "👁️ Visualizar"
            if st.button(rotulo_btn, key=f"prev_acervo_{doc_id}", use_container_width=True):
                st.session_state["acervo_preview_id"] = None if aberto_neste else doc_id
                st.rerun()

        if st.session_state.get("acervo_preview_id") == doc_id:
            st.divider()
            _exibir_preview_pdf(caminho, f"{titulo} ({versao})", str(doc_id))

        if is_admin:
            with st.expander("✏️ Editar Campos do Documento (Admin)", expanded=False):
                with st.form(key=f"form_edit_doc_{doc_id}"):
                    fe1, fe2 = st.columns(2)
                    ed_titulo = fe1.text_input("Título", value=titulo)
                    ed_tipo = fe2.text_input("Tipo de Documento", value=tipo_doc)

                    lista_pastas = (
                        list(PASTAS_ACERVO.keys())
                        if "PASTAS_ACERVO" in globals() and PASTAS_ACERVO
                        else [pasta]
                    )
                    if pasta not in lista_pastas:
                        lista_pastas = [pasta] + lista_pastas
                    ed_pasta = fe1.selectbox("Pasta", options=lista_pastas, index=lista_pastas.index(pasta))

                    ed_versao = fe2.text_input("Versão", value=versao)
                    ed_emissao = fe1.text_input("Data de Emissão", value="" if dt_emissao == "—" else dt_emissao)
                    ed_validade = fe2.text_input("Data de Validade", value=dt_validade)
                    ed_empresa = fe1.text_input("Empresa", value=empresa)

                    opcoes_sit = ["Vigente", "Histórico"]
                    idx_sit = 0 if status_vig.lower() == "vigente" else 1
                    ed_status = fe2.selectbox("Situação", options=opcoes_sit, index=idx_sit)
                    ed_obs = st.text_area("Observações", value=obs)

                    if st.form_submit_button("💾 Salvar Alterações", use_container_width=True):
                        if not ed_titulo.strip():
                            st.error("O título não pode ficar vazio.")
                        else:
                            conn = sqlite3.connect(db_name, timeout=10.0)
                            try:
                                cur = conn.cursor()
                                if ed_status == "Vigente":
                                    cur.execute(
                                        """
                                        UPDATE acervo_documentos
                                        SET status_vigencia = 'Histórico'
                                        WHERE LOWER(TRIM(empresa)) = LOWER(TRIM(?))
                                          AND LOWER(TRIM(pasta)) = LOWER(TRIM(?))
                                          AND LOWER(TRIM(tipo_documento)) = LOWER(TRIM(?))
                                          AND id != ?
                                        """,
                                        (ed_empresa.strip(), ed_pasta.strip(), ed_tipo.strip(), doc_id),
                                    )
                                cur.execute(
                                    """
                                    UPDATE acervo_documentos
                                    SET empresa = ?,
                                        pasta = ?,
                                        tipo_documento = ?,
                                        titulo = ?,
                                        versao = ?,
                                        status_vigencia = ?,
                                        data_emissao = ?,
                                        data_validade = ?,
                                        observacoes = ?
                                    WHERE id = ?
                                    """,
                                    (
                                        ed_empresa.strip(),
                                        ed_pasta.strip(),
                                        ed_tipo.strip(),
                                        ed_titulo.strip(),
                                        ed_versao.strip(),
                                        ed_status,
                                        ed_emissao.strip(),
                                        ed_validade.strip(),
                                        ed_obs.strip(),
                                        doc_id,
                                    ),
                                )
                                conn.commit()
                            finally:
                                conn.close()

                            if callable(registrar_log_func):
                                registrar_log_func(
                                    st.session_state.get("nome_usuario", "Administrador"),
                                    ed_empresa.strip() or empresa,
                                    f"Editou documento ID {doc_id}: '{ed_titulo.strip()}' ({ed_versao.strip()})",
                                )
                            st.rerun()

            with st.expander("⚙️ Gerenciar Vigência ou Excluir (Admin)", expanded=False):
                ca_a, ca_b = st.columns(2)
                novo_status_item = ca_a.selectbox(
                    "Situação",
                    ["Vigente", "Histórico"],
                    index=0 if status_vig.lower() == "vigente" else 1,
                    key=f"sel_vig_{doc_id}",
                )
                if ca_b.button("💾 Atualizar Situação", key=f"btn_vig_{doc_id}", use_container_width=True):
                    conn = sqlite3.connect(db_name, timeout=10.0)
                    try:
                        cur = conn.cursor()
                        if novo_status_item == "Vigente":
                            cur.execute(
                                """
                                UPDATE acervo_documentos
                                SET status_vigencia = 'Histórico'
                                WHERE LOWER(TRIM(empresa)) = LOWER(TRIM(?))
                                  AND LOWER(TRIM(pasta)) = LOWER(TRIM(?))
                                  AND LOWER(TRIM(tipo_documento)) = LOWER(TRIM(?))
                                  AND id != ?
                                """,
                                (empresa, pasta, tipo_doc, doc_id),
                            )
                        cur.execute(
                            "UPDATE acervo_documentos SET status_vigencia = ? WHERE id = ?",
                            (novo_status_item, doc_id),
                        )
                        conn.commit()
                    finally:
                        conn.close()
                    if callable(registrar_log_func):
                        registrar_log_func(
                            st.session_state.get("nome_usuario", "Administrador"),
                            empresa,
                            f"Alterou vigência do doc '{titulo}' ({versao}) para {novo_status_item}",
                        )
                    st.rerun()

                conf_exc = st.checkbox(
                    "Confirmo excluir este documento permanentemente (guarda de 20 anos)",
                    key=f"chk_exc_acervo_{doc_id}",
                )
                if st.button("🗑️ Excluir Documento", key=f"btn_exc_acervo_{doc_id}", type="secondary"):
                    if conf_exc:
                        conn = sqlite3.connect(db_name, timeout=10.0)
                        try:
                            cur = conn.cursor()
                            cur.execute("DELETE FROM acervo_documentos WHERE id = ?", (doc_id,))
                            conn.commit()
                        finally:
                            conn.close()
                        try:
                            if os.path.exists(caminho):
                                os.remove(caminho)
                        except Exception:
                            pass
                        if st.session_state.get("acervo_preview_id") == doc_id:
                            st.session_state["acervo_preview_id"] = None
                        if callable(registrar_log_func):
                            registrar_log_func(
                                st.session_state.get("nome_usuario", "Administrador"),
                                empresa,
                                f"Excluiu documento do acervo: '{titulo}' ({versao})",
                            )
                        st.rerun()
                    else:
                        st.warning("Marque a caixa de confirmação para excluir.")

def _atualizar_documento_acervo(
    db_name: str,
    doc_id: int,
    titulo: str,
    tipo_documento: str,
    pasta: str,
    versao: str,
    data_emissao: str,
    empresa: str,
    status_vigencia: str,
) -> None:
    conn = sqlite3.connect(db_name, timeout=10.0)
    try:
        conn.execute(
            """
            UPDATE acervo_documentos
            SET titulo = ?,
                tipo_documento = ?,
                pasta = ?,
                versao = ?,
                data_emissao = ?,
                empresa = ?,
                status_vigencia = ?
            WHERE id = ?
            """,
            (
                titulo.strip(),
                tipo_documento.strip(),
                pasta.strip(),
                versao.strip(),
                data_emissao.strip(),
                empresa.strip(),
                status_vigencia.strip(),
                int(doc_id),
            ),
        )
        conn.commit()
    finally:
        conn.close()

def _renderizar_editor_documento(
    row: pd.Series,
    db_name: str,
    registrar_log_func=None,
) -> None:
    doc_id = int(row["id"])
    with st.expander(f"✏️ Editar dados — {row['titulo']} ({row['versao']})", expanded=False):
        with st.form(key=f"form_edit_doc_{doc_id}"):
            c1, c2 = st.columns(2)
            novo_titulo = c1.text_input("Título", value=str(row.get("titulo") or ""))
            novo_tipo = c2.text_input("Tipo de documento", value=str(row.get("tipo_documento") or ""))

            lista_pastas = list(PASTAS_ACERVO.keys()) if "PASTAS_ACERVO" in globals() else [str(row.get("pasta") or "Geral")]
            pasta_atual = str(row.get("pasta") or lista_pastas[0])
            idx_pasta = lista_pastas.index(pasta_atual) if pasta_atual in lista_pastas else 0
            nova_pasta = c1.selectbox("Pasta", options=lista_pastas, index=idx_pasta)

            nova_versao = c2.text_input("Versão", value=str(row.get("versao") or "v1"))
            nova_data = c1.text_input("Data de emissão", value=str(row.get("data_emissao") or ""))
            nova_empresa = c2.text_input("Empresa", value=str(row.get("empresa") or ""))

            opcoes_vig = ["vigente", "historico"]
            vig_atual = str(row.get("status_vigencia") or "vigente").strip().lower()
            idx_vig = opcoes_vig.index(vig_atual) if vig_atual in opcoes_vig else 0
            nova_vig = st.selectbox("Status de vigência", options=opcoes_vig, index=idx_vig)

            salvar = st.form_submit_button("💾 Salvar alterações", use_container_width=True)
            if salvar:
                if not novo_titulo.strip():
                    st.error("O título não pode ficar vazio.")
                else:
                    _atualizar_documento_acervo(
                        db_name=db_name,
                        doc_id=doc_id,
                        titulo=novo_titulo,
                        tipo_documento=novo_tipo,
                        pasta=nova_pasta,
                        versao=nova_versao,
                        data_emissao=nova_data,
                        empresa=nova_empresa,
                        status_vigencia=nova_vig,
                    )
                    if callable(registrar_log_func):
                        registrar_log_func(
                            st.session_state.get("nome_usuario", "Administrador"),
                            nova_empresa.strip() or str(row.get("empresa") or ""),
                            f"Editou documento ID {doc_id}: {novo_titulo.strip()} ({nova_versao.strip()})",
                        )
                    st.success("Dados atualizados.")
                    st.rerun()

def renderizar_modulo_acervo(
    DB_NAME: str,
    is_admin: bool,
    emp_usuario: str = "",
    registrar_log_func=None,
) -> None:
    _garantir_tabela_acervo(DB_NAME)
    pasta_base = _obter_pasta_base_acervo()

    st.title("📂 Acervo Técnico SST — Documentos do Cliente")
    st.caption(
        "Repositório oficial de documentos em PDF elaborado pela Cassilab & Ízitus, "
        "organizado por pastas e com controle de versões (Vigente e Histórico de 20 anos)."
    )

    if "msg_acervo_sucesso" in st.session_state and st.session_state["msg_acervo_sucesso"]:
        st.success(st.session_state.pop("msg_acervo_sucesso"))

    empresas_disp = _listar_empresas_disponiveis(DB_NAME, is_admin, emp_usuario)

    emp_ativa = (
        str(st.query_params.get("emp") or "").strip()
        or str(emp_usuario or "").strip()
        or str(st.session_state.get("empresa_selecionada") or "").strip()
        or str(st.session_state.get("empresa_ativa") or "").strip()
    )

    if is_admin:
        with st.expander("📤 Inserir Novo Documento PDF no Acervo", expanded=False):
            if not emp_ativa or emp_ativa.lower() in ("todas", "todas as empresas", "geral", "todos"):
                st.info("Selecione uma empresa em 'Empresa Ativa (Global)' no menu lateral.")
            else:
                st.markdown(f"**Empresa:** `{emp_ativa}`")
                col_p1, col_p2 = st.columns(2)
                pasta_upload = col_p1.selectbox(
                    "Pasta / Área *",
                    options=list(PASTAS_ACERVO.keys()),
                    key="acervo_pasta_up",
                )
                subtipos_opcoes = PASTAS_ACERVO.get(pasta_upload, ["Outro"])
                tipo_sel = col_p2.selectbox("Tipo de Documento *", options=subtipos_opcoes, key="acervo_tipo_up")

                subpasta_cipa = ""
                if pasta_upload == "CIPA":
                    subpasta_cipa = st.selectbox(
                        "Pasta dentro da CIPA",
                        options=[
                            "Gestão 2025/2026",
                            "Gestão 2026/2027",
                            "Eleições e Atas",
                            "SIPAT e Ações",
                            "Outra pasta...",
                        ],
                        key="acervo_cipa_subpasta",
                    )
                    if subpasta_cipa == "Outra pasta...":
                        subpasta_cipa = st.text_input(
                            "Nome da pasta dentro da CIPA *",
                            placeholder="Ex.: Gestão 2024/2025",
                            key="acervo_cipa_subpasta_custom",
                        ).strip()

                tipo_documento_final = tipo_sel
                if tipo_sel == "Outro":
                    tipo_documento_final = st.text_input(
                        "Especifique o Tipo de Documento *",
                        placeholder="Ex.: Laudo de Insalubridade / PPR / etc.",
                        key="acervo_tipo_outro",
                    ).strip()

                versao_sugerida = _proxima_versao(
                    DB_NAME, emp_ativa, pasta_upload, tipo_documento_final or tipo_sel
                )

                col_d1, col_d2, col_d3, col_d4 = st.columns([2, 1, 1.2, 1.2])
                titulo_doc = col_d1.text_input(
                    "Título / Identificação do Documento *",
                    placeholder="Ex.: PGR 2026 - Unidade Matriz",
                    key="acervo_titulo_up",
                )
                versao_doc = col_d2.text_input("Versão", value=versao_sugerida, key="acervo_versao_up")
                status_doc = col_d3.selectbox(
                    "Situação de Vigência",
                    options=["Vigente", "Histórico"],
                    index=0,
                    help="Use 'Vigente' para o documento atual (rebaixará versões anteriores do mesmo tipo para Histórico) ou 'Histórico' para subir arquivos antigos dos 20 anos.",
                    key="acervo_status_up",
                )
                data_emissao_dt = col_d4.date_input(
                    "Data de Emissão",
                    value=datetime.now().date(),
                    format="DD/MM/YYYY",
                    key="acervo_dt_emissao_up",
                )

                col_v1, col_v2 = st.columns([1.2, 2.8])
                tem_validade = col_v1.checkbox("Informar data de validade", value=False, key="acervo_tem_val")
                data_validade_str = ""
                if tem_validade:
                    dt_val = col_v2.date_input("Data de Validade", format="DD/MM/YYYY", key="acervo_dt_val_up")
                    data_validade_str = dt_val.strftime("%d/%m/%Y")

                observacoes_doc = st.text_area(
                    "Observações (opcional)",
                    placeholder="Ex.: Revisão após alteração de layout / entrega técnica.",
                    height=70,
                    key="acervo_obs_up",
                )

                arquivo_pdf = st.file_uploader(
                    "Arquivo PDF *",
                    type=["pdf"],
                    accept_multiple_files=False,
                    key="acervo_file_pdf",
                )

                enviar_aviso_opt = st.radio(
                    "Deseja enviar o aviso ao cliente desse novo documento?",
                    options=["Não", "Sim"],
                    index=0,
                    horizontal=True,
                    key="acervo_enviar_aviso",
                )

                destinatarios_selecionados = []
                if enviar_aviso_opt == "Sim":
                    contatos_emp = _buscar_emails_empresa(DB_NAME, emp_ativa)
                    if contatos_emp:
                        opcoes_labels = [f"{c['nome']} <{c['email']}> ({c['origem']})" for c in contatos_emp]
                        escolhidos = st.multiselect(
                            "Usuários / E-mails cadastrados que receberão o aviso:",
                            options=opcoes_labels,
                            default=opcoes_labels,
                            key="acervo_dest_mult",
                        )
                        for lbl in escolhidos:
                            idx = opcoes_labels.index(lbl)
                            destinatarios_selecionados.append(contatos_emp[idx])
                    else:
                        st.warning(
                            "Nenhum e-mail encontrado para esta empresa em `usuarios_sistema` ou `empresas`. "
                            "O documento será salvo normalmente, sem envio de e-mail."
                        )

                if st.button("💾 Salvar Documento no Acervo", type="primary", key="btn_salvar_acervo"):
                    valido_pdf, bytes_pdf, msg_erro_pdf = _validar_pdf(arquivo_pdf)
                    if not titulo_doc.strip():
                        st.error("Informe o título do documento.")
                    elif not (tipo_documento_final or "").strip():
                        st.error("Informe o tipo de documento.")
                    elif not valido_pdf:
                        st.error(msg_erro_pdf)
                    else:
                        tipo_limpo = tipo_documento_final.strip()
                        titulo_limpo = titulo_doc.strip()
                        versao_limpa = (versao_doc or "v1").strip()
                        dt_emissao_str = data_emissao_dt.strftime("%d/%m/%Y")
                        agora_str = datetime.now().strftime("%d/%m/%Y %H:%M")
                        usuario_logado = str(st.session_state.get("nome_usuario", "Administrador"))

                        subpasta_fisica = os.path.join(
                            pasta_base,
                            _sanitizar_nome_arquivo(emp_ativa),
                            _sanitizar_nome_arquivo(pasta_upload),
                        )
                        os.makedirs(subpasta_fisica, exist_ok=True)

                        nome_disco = (
                            f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
                            f"{_sanitizar_nome_arquivo(tipo_limpo)}_"
                            f"{_sanitizar_nome_arquivo(versao_limpa)}_"
                            f"{_sanitizar_nome_arquivo(titulo_limpo)}.pdf"
                        )
                        caminho_completo = os.path.join(subpasta_fisica, nome_disco)

                        with open(caminho_completo, "wb") as f_out:
                            f_out.write(bytes_pdf)

                        conn = sqlite3.connect(DB_NAME, timeout=10.0)
                        try:
                            cur = conn.cursor()
                            if status_doc == "Vigente":
                                cur.execute(
                                    """
                                    UPDATE acervo_documentos
                                    SET status_vigencia = 'Histórico'
                                    WHERE LOWER(TRIM(empresa)) = LOWER(TRIM(?))
                                      AND LOWER(TRIM(pasta)) = LOWER(TRIM(?))
                                      AND LOWER(TRIM(tipo_documento)) = LOWER(TRIM(?))
                                      AND status_vigencia = 'Vigente'
                                    """,
                                    (emp_ativa, pasta_upload, tipo_limpo),
                                )

                            cur.execute(
                                """
                                INSERT INTO acervo_documentos (
                                    empresa, pasta, tipo_documento, titulo, versao, status_vigencia,
                                    data_emissao, data_validade, observacoes, nome_original,
                                    caminho_arquivo, tamanho_bytes, aviso_enviado, destinatarios_aviso,
                                    data_aviso, enviado_por, data_upload
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    emp_ativa,
                                    pasta_upload,
                                    tipo_limpo,
                                    titulo_limpo,
                                    versao_limpa,
                                    status_doc,
                                    dt_emissao_str,
                                    data_validade_str,
                                    (observacoes_doc or "").strip(),
                                    arquivo_pdf.name,
                                    caminho_completo,
                                    len(bytes_pdf),
                                    "Não",
                                    "",
                                    "",
                                    usuario_logado,
                                    agora_str,
                                ),
                            )
                            novo_id = cur.lastrowid
                            conn.commit()

                            resumo_aviso = ""
                            if enviar_aviso_opt == "Sim" and destinatarios_selecionados:
                                enviados_ok = []
                                falhas_envio = []
                                for dest in destinatarios_selecionados:
                                    ok_mail, info_mail = _enviar_aviso_email(
                                        destinatario_nome=dest["nome"],
                                        destinatario_email=dest["email"],
                                        empresa=emp_ativa,
                                        pasta=pasta_upload,
                                        tipo_doc=tipo_limpo,
                                        titulo=titulo_limpo,
                                        versao=versao_limpa,
                                        status_vigencia=status_doc,
                                        data_emissao=dt_emissao_str,
                                    )
                                    if ok_mail:
                                        enviados_ok.append(dest["email"])
                                    else:
                                        falhas_envio.append(f"{dest['email']} ({info_mail})")

                                if enviados_ok:
                                    cur.execute(
                                        """
                                        UPDATE acervo_documentos
                                        SET aviso_enviado = 'Sim', destinatarios_aviso = ?, data_aviso = ?
                                        WHERE id = ?
                                        """,
                                        (", ".join(enviados_ok), agora_str, novo_id),
                                    )
                                    conn.commit()
                                    resumo_aviso = f" | Aviso enviado para: {', '.join(enviados_ok)}"

                                if falhas_envio:
                                    st.warning("Falha no envio de e-mail para: " + "; ".join(falhas_envio))
                        finally:
                            conn.close()

                        if callable(registrar_log_func):
                            registrar_log_func(
                                usuario_logado,
                                emp_ativa,
                                f"Inseriu PDF '{titulo_limpo}' ({pasta_upload} / {tipo_limpo} / {versao_limpa} / {status_doc})",
                            )

                        st.session_state["msg_acervo_sucesso"] = (
                            f"✅ Documento '{titulo_limpo}' ({versao_limpa}) salvo em {pasta_upload}!{resumo_aviso}"
                        )
                        st.rerun()

    st.markdown("---")

    # ==========================================
    # BUSCA E NAVEGAÇÃO POR PASTAS
    # ==========================================
    busca_texto = st.text_input(
        "Buscar documento (título, tipo, versão ou data)",
        placeholder="Ex.: PGR, LTCAT, AET, 2026...",
        key="acervo_busca_txt",
    ).strip().lower()

    conn = sqlite3.connect(DB_NAME, timeout=10.0)
    try:
        if emp_ativa and emp_ativa.lower() not in ("todas", "todas as empresas", "geral", "todos"):
            df_docs = pd.read_sql(
                "SELECT * FROM acervo_documentos WHERE LOWER(TRIM(empresa)) = LOWER(TRIM(?)) ORDER BY id DESC",
                conn,
                params=(emp_ativa,),
            )
        else:
            df_docs = pd.read_sql(
                "SELECT * FROM acervo_documentos ORDER BY id DESC",
                conn,
            )
    finally:
        conn.close()

    if not df_docs.empty and busca_texto:
        mascara = (
            df_docs["titulo"].astype(str).str.lower().str.contains(busca_texto, na=False)
            | df_docs["tipo_documento"].astype(str).str.lower().str.contains(busca_texto, na=False)
            | df_docs["versao"].astype(str).str.lower().str.contains(busca_texto, na=False)
            | df_docs["data_emissao"].astype(str).str.lower().str.contains(busca_texto, na=False)
            | df_docs["empresa"].astype(str).str.lower().str.contains(busca_texto, na=False)
        )
        df_docs = df_docs[mascara]

    # Visualizador rápido de PDF selecionado
    preview_id = st.session_state.get("acervo_preview_id")
    if preview_id is not None and not df_docs.empty:
        match_prev = df_docs[df_docs["id"] == preview_id]
        if not match_prev.empty:
            r_prev = match_prev.iloc[0]
            with st.container(border=True):
                c_p1, c_p2 = st.columns([0.85, 0.15])
                c_p1.markdown(f"### 📄 Visualizador de PDF — {r_prev['titulo']} ({r_prev['versao']})")
                if c_p2.button("✖ Fechar", key="btn_fechar_prev_acervo", use_container_width=True):
                    st.session_state["acervo_preview_id"] = None
                    st.rerun()
                _exibir_preview_pdf(str(r_prev["caminho_arquivo"]), str(r_prev["titulo"]))

    if df_docs is None or df_docs.empty:
        st.caption("Nenhum documento disponível para gerar arquivo ZIP.")
    else:
        chave_emp = _sanitizar_nome_arquivo(str(emp_ativa or "empresa"))
        zip_bytes, qtd_zip = _gerar_zip_documentos(df_docs, chave_emp)

        if qtd_zip > 0:
            st.download_button(
                label=f"📦 Baixar Todos os Documentos (.ZIP) — {qtd_zip} arquivo(s)",
                data=zip_bytes,
                file_name=f"acervo_{chave_emp}.zip",
                mime="application/zip",
                key=f"dl_zip_acervo_{chave_emp}_{len(df_docs)}",
            )
        else:
            st.warning(
                f"Foram encontrados {len(df_docs)} registro(s) no banco, mas nenhum arquivo PDF foi localizado no disco do servidor para montar o ZIP."
            )

    # Pastas organizadas por área
    abas_pastas = st.tabs(list(PASTAS_ACERVO.keys()))

    for aba_ui, nome_pasta in zip(abas_pastas, PASTAS_ACERVO.keys()):
        with aba_ui:
            df_pasta = (
                df_docs[df_docs["pasta"].astype(str).str.strip() == nome_pasta]
                if not df_docs.empty
                else pd.DataFrame()
            )

            if df_pasta.empty:
                st.info(f"Nenhum documento cadastrado na pasta **{nome_pasta}** para o filtro atual.")
                continue

            df_vigentes = df_pasta[df_pasta["status_vigencia"].astype(str).str.lower() == "vigente"]
            df_historico = df_pasta[df_pasta["status_vigencia"].astype(str).str.lower() != "vigente"]

            st.subheader("🟢 Documentos Vigentes")
            if df_vigentes.empty:
                st.caption("Nenhum documento marcado como vigente nesta pasta.")
            else:
                df_vigentes_ord = _ordenar_por_tipo_e_versao_desc(df_vigentes)
                for _, r_vig in df_vigentes_ord.iterrows():
                    _renderizar_card_documento(r_vig, is_admin, DB_NAME, registrar_log_func)

            st.markdown("")
            with st.expander(
                f"🗂️ Histórico de Versões — Guarda de 20 anos ({len(df_historico)} registro(s))",
                expanded=False,
            ):
                if df_historico.empty:
                    st.caption("Nenhuma versão anterior ou arquivada nesta pasta.")
                else:
                    df_historico_ord = _ordenar_por_tipo_e_versao_desc(df_historico)
                    for _, r_hist in df_historico_ord.iterrows():
                        _renderizar_card_documento(r_hist, is_admin, DB_NAME, registrar_log_func)

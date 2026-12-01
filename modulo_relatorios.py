def _carregar_df_extintores_relatorio(DB_NAME, conn, empresa_filtro, is_admin, emp_usuario):
    from modulo_extintores_hidrantes import listar_extintores_por_empresa

    try:
        init_extintores_db(DB_NAME)
        nome_alvo = ""
        if is_admin and empresa_filtro and empresa_filtro != "Todas as Empresas":
            nome_alvo = " ".join(str(empresa_filtro).strip().lower().split())
        elif not is_admin and emp_usuario:
            nome_alvo = " ".join(str(emp_usuario).strip().lower().split())

        conn_emp = sqlite3.connect(DB_NAME, timeout=10.0)
        try:
            df_todos = pd.read_sql("SELECT * FROM extintores", conn_emp)
            st.write("DEBUG empresa_filtro:", empresa_filtro, "| emp_usuario:", emp_usuario)
            st.write(
                "DEBUG empresa_ids no banco:",
                df_todos["empresa_id"].unique().tolist() if "empresa_id" in df_todos.columns else "sem coluna",
            )
            st.write("DEBUG total linhas na tabela extintores:", len(df_todos))

            if not nome_alvo:
                df_ext = df_todos
            else:
                candidatos_id = set()
                cur = conn_emp.cursor()
                for tabela in ["empresas", "clientes", "cad_empresas", "base_empresas"]:
                    try:
                        cur.execute(f"SELECT * FROM {tabela}")
                        rows = cur.fetchall()
                        cols = [d[0].lower() for d in cur.description]
                        idx_nome = next((i for i, c in enumerate(cols) if any(k in c for k in ["nome", "razao", "empresa"])), None)
                        if idx_nome is not None:
                            for r in rows:
                                n_tab = " ".join(str(r[idx_nome] or "").strip().lower().split())
                                if n_tab == nome_alvo:
                                    for val in r:
                                        if val is not None and str(val).strip():
                                            candidatos_id.add(str(val).strip())
                    except Exception:
                        continue
                candidatos_id.add(str(empresa_filtro or emp_usuario or "").strip())
                st.write("DEBUG candidatos_id:", list(candidatos_id))

                lista_regs = []
                vistos_ids = set()
                for cid in candidatos_id:
                    if not cid:
                        continue
                    for reg in listar_extintores_por_empresa(cid, db_path=DB_NAME):
                        rid = reg.get("id")
                        if rid not in vistos_ids:
                            vistos_ids.add(rid)
                            lista_regs.append(reg)

                if lista_regs:
                    df_ext = pd.DataFrame(lista_regs)
                else:
                    df_ext = df_todos[
                        df_todos["empresa_id"].astype(str).str.strip().str.lower().isin({c.lower() for c in candidatos_id})
                    ] if "empresa_id" in df_todos.columns else df_todos
        finally:
            conn_emp.close()
    except Exception as e:
        st.write("DEBUG erro:", e)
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

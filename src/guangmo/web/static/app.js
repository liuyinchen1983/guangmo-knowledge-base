(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  async function adminPost(path, payload) {
    const response = await fetch(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-GM-Admin": "1",
      },
      body: JSON.stringify(payload || {}),
    });
    let data = {};
    try {
      data = await response.json();
    } catch (error) {
      data = {};
    }
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || "请求失败（HTTP " + response.status + "）");
    }
    return data;
  }

  /* ---------- 复制全文 ---------- */
  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }

  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-copy-url]");
    if (!button) return;
    const original = button.textContent;
    button.disabled = true;
    try {
      const response = await fetch(button.dataset.copyUrl, { cache: "no-store" });
      if (!response.ok) throw new Error("读取失败");
      const text = await response.text();
      await copyText(text);
      button.textContent = "已复制";
    } catch (error) {
      button.textContent = "复制失败";
    } finally {
      window.setTimeout(() => {
        button.textContent = original;
        button.disabled = false;
      }, 1500);
    }
  });

  /* ---------- 阅读字号 ---------- */
  const FONT_KEY = "guangmo-font-large";
  if (document.body.classList.contains("reading")) {
    if (localStorage.getItem(FONT_KEY) === "1") {
      document.body.classList.add("font-large");
    }
    $$("[data-font-toggle]").forEach((button) => {
      button.addEventListener("click", () => {
        const large = document.body.classList.toggle("font-large");
        localStorage.setItem(FONT_KEY, large ? "1" : "0");
        button.textContent = large ? "常规字号" : "字号";
      });
      if (document.body.classList.contains("font-large")) {
        button.textContent = "常规字号";
      }
    });
  }

  /* ---------- 阅读进度 ---------- */
  if (document.body.classList.contains("reading")) {
    const bar = $("#reading-progress");
    const update = () => {
      if (!bar) return;
      const doc = document.documentElement;
      const total = doc.scrollHeight - doc.clientHeight;
      const ratio = total > 0 ? Math.min(1, Math.max(0, doc.scrollTop / total)) : 0;
      bar.style.width = (ratio * 100).toFixed(2) + "%";
    };
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();
  }

  /* ---------- 搜索定位段落 ---------- */
  if (window.location.hash.startsWith("#p-")) {
    const target = document.getElementById(window.location.hash.slice(1));
    if (target) {
      target.classList.add("flash");
      window.setTimeout(() => target.classList.remove("flash"), 2000);
    }
  }

  /* ---------- 自动聚焦 ---------- */
  const autofocus = $("[data-autofocus]");
  if (autofocus) {
    autofocus.focus({ preventScroll: true });
    const value = autofocus.value;
    autofocus.setSelectionRange(value.length, value.length);
  }

  /* ---------- 快捷键 ---------- */
  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
    const tag = (document.activeElement && document.activeElement.tagName) || "";
    if (["INPUT", "TEXTAREA", "SELECT"].includes(tag)) return;
    const search = $(".top-search input");
    if (search) {
      event.preventDefault();
      search.focus();
    }
  });

  /* ---------- 智能问答 ---------- */
  if (document.body.classList.contains("ask")) {
    const askResult = $("#ask-result");
    const askForm = $("[data-ask-form]");
    const askTextarea = $("#ask-question");
    const askSubmit = $(".ask-submit");
    const askLoading = $("[data-ask-loading]");
    const askTimer = $("[data-ask-timer]");
    const askCount = $("[data-ask-count]");
    let timerId = null;

    const money = (value) => {
      const number = Number(value || 0);
      return "¥" + (Number.isFinite(number) ? number.toFixed(4) : "0.0000");
    };

    function updateCount() {
      if (!askTextarea || !askCount) return;
      askCount.textContent = askTextarea.value.length + " / 500";
    }

    function setTestResult(text, ok) {
      $$("[data-ask-test-result]").forEach((node) => {
        node.textContent = text;
        node.className = "usage-test-result" + (ok ? " ok" : " is-error");
      });
    }

    function renderRecent(rows) {
      const target = $("[data-usage-recent]");
      if (!target) return;
      target.replaceChildren();
      if (!Array.isArray(rows) || !rows.length) {
        const empty = document.createElement("p");
        empty.className = "usage-empty";
        empty.textContent = "还没有问答记录。";
        target.appendChild(empty);
        return;
      }
      rows.forEach((row) => {
        const ok = row.status === "ok";
        const item = document.createElement("div");
        item.className = "usage-row" + (ok ? "" : " is-error");
        const left = document.createElement("div");
        const question = document.createElement("span");
        question.className = "usage-q";
        question.textContent = row.question_preview || "（无问题）";
        const meta = document.createElement("small");
        meta.textContent = (row.created_at || "").slice(5, 16) +
          " · " + (ok ? "成功" : "失败");
        left.append(question, meta);
        const right = document.createElement("div");
        right.className = "usage-num";
        const tokens = document.createElement("b");
        tokens.textContent = Number(row.total_tokens || 0).toLocaleString("zh-CN");
        const cost = document.createElement("small");
        cost.textContent = money(row.cost_cny);
        right.append(tokens, cost);
        item.append(left, right);
        target.appendChild(item);
      });
    }

    async function refreshUsage() {
      try {
        const response = await fetch("/ask/usage", { cache: "no-store" });
        if (!response.ok) return;
        const data = await response.json();
        const usage = data.usage || {};
        const config = data.config || {};
        const cost = Number(usage.today_cost || 0);
        const budget = Number(config.daily_budget_cny || 0);
        const pct = budget > 0 ? Math.min(100, cost / budget * 100) : 0;
        const set = (selector, value) => {
          const node = $(selector);
          if (node) node.textContent = value;
        };
        set("[data-usage-cost]", money(cost));
        set("[data-usage-runs]", usage.today_runs || 0);
        set("[data-usage-month]", money(usage.month_cost));
        set("[data-usage-tokens]",
          Number(usage.today_tokens || 0).toLocaleString("zh-CN"));
        set("[data-usage-month-runs]", usage.month_runs || 0);
        const bar = $("[data-usage-bar]");
        if (bar) bar.style.width = pct.toFixed(1) + "%";
        renderRecent(usage.recent || []);
      } catch (error) {
        /* 用量刷新失败不影响提问结果展示 */
      }
    }

    async function testKey(button) {
      const original = button.textContent;
      button.disabled = true;
      button.textContent = "正在测试…";
      setTestResult("正在连接模型服务…", true);
      try {
        const response = await fetch("/ask/test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        });
        let data = {};
        try {
          data = await response.json();
        } catch (error) {
          data = {};
        }
        if (!response.ok || !data.ok) {
          throw new Error(data.error || "连接失败（HTTP " + response.status + "）");
        }
        setTestResult(data.message || "连接正常。", true);
        await refreshUsage();
      } catch (error) {
        setTestResult(error.message, false);
      } finally {
        button.disabled = false;
        button.textContent = original;
      }
    }

    $$("[data-ask-test]").forEach((button) => {
      button.addEventListener("click", () => testKey(button));
    });

    if (askTextarea) {
      askTextarea.addEventListener("input", updateCount);
      updateCount();
    }

    $$("[data-ask-example]").forEach((button) => {
      button.addEventListener("click", () => {
        if (!askTextarea) return;
        askTextarea.value = button.dataset.askExample || "";
        updateCount();
        askTextarea.focus();
        askTextarea.setSelectionRange(askTextarea.value.length,
          askTextarea.value.length);
      });
    });

    document.addEventListener("click", (event) => {
      const again = event.target.closest("[data-ask-again]");
      if (!again || !askTextarea) return;
      askTextarea.focus();
      askTextarea.select();
      askTextarea.scrollIntoView({ behavior: "smooth", block: "center" });
    });

    if (askForm && askResult) {
      askForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const question = (askTextarea ? askTextarea.value : "").trim();
        if (!question) {
          askTextarea.focus();
          return;
        }
        askSubmit.disabled = true;
        askLoading.hidden = false;
        const started = performance.now();
        timerId = window.setInterval(() => {
          if (askTimer) {
            askTimer.textContent = ((performance.now() - started) / 1000).toFixed(1) + "s";
          }
        }, 100);
        try {
          const response = await fetch("/ask", {
            method: "POST",
            headers: {
              "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
              "X-Partial": "1",
            },
            body: new URLSearchParams({ q: question }),
          });
          const html = await response.text();
          if (!response.ok) {
            throw new Error("请求失败（HTTP " + response.status + "）");
          }
          askResult.innerHTML = html;
          askResult.scrollIntoView({ behavior: "smooth", block: "start" });
          await refreshUsage();
        } catch (error) {
          askResult.innerHTML = "";
          const card = document.createElement("article");
          card.className = "ask-error-card";
          card.dataset.askResult = "";
          const title = document.createElement("h2");
          title.textContent = "这次没有回答出来";
          const message = document.createElement("p");
          message.textContent = error.message;
          card.append(title, message);
          askResult.appendChild(card);
        } finally {
          askSubmit.disabled = false;
          askLoading.hidden = true;
          if (timerId) window.clearInterval(timerId);
          timerId = null;
        }
      });
    }
  }

  /* ---------- 删除文稿 ---------- */
  if ($$("[data-delete-id]").length) {
    let activeDialog = null;

    function closeDeleteDialog() {
      if (!activeDialog) return;
      if (activeDialog.open) activeDialog.close();
      activeDialog.remove();
      activeDialog = null;
    }

    function openDeleteDialog(button) {
      const articleId = Number(button.dataset.deleteId || 0);
      if (!articleId) return;
      const title = button.dataset.deleteTitle || "这篇文章";
      closeDeleteDialog();

      const dialog = document.createElement("dialog");
      dialog.className = "delete-dialog";
      const heading = document.createElement("h2");
      heading.textContent = "删除这篇文稿？";
      const target = document.createElement("p");
      target.className = "delete-target";
      target.textContent = "《" + title + "》";
      const note = document.createElement("p");
      note.className = "delete-note";
      note.textContent = "删除后会从文稿库、搜索和专题统计中移除。" +
        "正文、配图和原始页面会移到数据目录的 trash 文件夹留存，不会立即物理清除。" +
        "如果文章仍在公众号合集中，下次完整同步可能重新收录。";
      const status = document.createElement("p");
      status.className = "delete-dialog-status";
      status.setAttribute("aria-live", "polite");
      const actions = document.createElement("div");
      actions.className = "delete-dialog-actions";
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "btn ghost";
      cancel.textContent = "取消";
      const confirm = document.createElement("button");
      confirm.type = "button";
      confirm.className = "btn danger";
      confirm.textContent = "确认删除";
      actions.append(cancel, confirm);
      dialog.append(heading, target, note, status, actions);
      document.body.appendChild(dialog);
      activeDialog = dialog;

      let deleting = false;
      cancel.addEventListener("click", () => {
        if (!deleting) closeDeleteDialog();
      });
      dialog.addEventListener("cancel", (event) => {
        if (deleting) {
          event.preventDefault();
        } else {
          closeDeleteDialog();
        }
      });
      dialog.addEventListener("click", (event) => {
        if (event.target === dialog && !deleting) closeDeleteDialog();
      });
      confirm.addEventListener("click", async () => {
        deleting = true;
        cancel.disabled = true;
        confirm.disabled = true;
        status.dataset.kind = "";
        status.textContent = "正在删除…";
        try {
          const response = await fetch("/admin/delete", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-GM-Admin": "1",
            },
            body: JSON.stringify({ article_id: articleId }),
          });
          let data = {};
          try {
            data = await response.json();
          } catch (error) {
            data = {};
          }
          if (!response.ok || data.ok === false) {
            throw new Error(data.error || "请求失败（HTTP " + response.status + "）");
          }
          status.textContent = "已删除，正在刷新…";
          window.setTimeout(() => {
            if (document.body.classList.contains("reading")) {
              window.location.href = "/";
            } else {
              window.location.reload();
            }
          }, 700);
        } catch (error) {
          deleting = false;
          status.dataset.kind = "error";
          status.textContent = "删除失败：" + error.message;
          cancel.disabled = false;
          confirm.disabled = false;
        }
      });

      dialog.showModal();
      cancel.focus();
    }

    document.addEventListener("click", (event) => {
      const button = event.target.closest("[data-delete-id]");
      if (!button) return;
      event.preventDefault();
      event.stopPropagation();
      openDeleteDialog(button);
    });
  }

  /* ---------- 阅读器：修改文集 ---------- */
  const collectionEditor = $("[data-collection-editor]");
  if (collectionEditor) {
    const articleId = Number(collectionEditor.dataset.articleId || 0);
    const select = $("[data-collection-select]", collectionEditor);
    const message = $("[data-collection-msg]", collectionEditor);
    const save = $("[data-collection-save]", collectionEditor);
    const cancel = $("[data-collection-cancel]", collectionEditor);
    const editButton = $("[data-collection-edit]");
    const badge = $("[data-collection-badge]");
    const fact = $("[data-fact-collection] dd");

    const closeEditor = () => {
      collectionEditor.hidden = true;
      message.textContent = "";
      message.classList.remove("error");
    };

    if (editButton) {
      editButton.addEventListener("click", () => {
        collectionEditor.hidden = !collectionEditor.hidden;
        if (!collectionEditor.hidden) {
          message.textContent = "";
          message.classList.remove("error");
          select.focus();
        }
      });
    }
    if (cancel) cancel.addEventListener("click", closeEditor);
    if (save) {
      save.addEventListener("click", async () => {
        save.disabled = true;
        message.classList.remove("error");
        message.textContent = "正在保存…";
        try {
          const data = await adminPost("/admin/collection", {
            article_id: articleId,
            collection: select.value,
          });
          if (badge) {
            badge.textContent = data.name;
            badge.style.setProperty("--collection", data.color || "#8A8178");
            if (badge.tagName === "A") {
              badge.href = "/?collection=" + encodeURIComponent(data.code);
            }
          }
          if (fact) {
            fact.textContent = data.name + (data.manual ? "（人工）" : "（自动）");
          }
          select.value = data.manual ? data.code : "auto";
          message.textContent = data.manual
            ? "已固定为《" + data.name + "》"
            : "已恢复自动归类：《" + data.name + "》（" +
              Math.round(Number(data.confidence || 0) * 100) + "%）";
          window.setTimeout(closeEditor, 1800);
        } catch (error) {
          message.classList.add("error");
          message.textContent = "保存失败：" + error.message;
        } finally {
          save.disabled = false;
        }
      });
    }
  }

  /* ---------- 管理文集 ---------- */
  if (document.body.classList.contains("collections")) {
    const dialog = $("#collection-dialog");
    const dialogTitle = $("#collection-dialog-title");
    const dialogNote = $("#collection-dialog-note");
    const dialogFields = $("#collection-dialog-fields");
    const dialogName = $("#collection-form-name");
    const dialogDescription = $("#collection-form-description");
    const dialogColor = $("#collection-form-color");
    const dialogMessage = $("#collection-dialog-msg");
    const dialogSave = $("#collection-dialog-save");
    const dialogCancel = $("[data-collection-dialog-cancel]");
    let dialogMode = "create";
    let dialogCode = "";

    function setDialogMessage(text, isError) {
      if (!dialogMessage) return;
      dialogMessage.textContent = text || "";
      dialogMessage.classList.toggle("error", Boolean(isError));
    }

    function openCollectionDialog(mode, data) {
      if (!dialog) return;
      dialogMode = mode;
      dialogCode = data && data.code ? data.code : "";
      dialogFields.hidden = mode === "delete";
      dialogNote.hidden = mode !== "delete";
      setDialogMessage("");
      dialogName.value = (data && data.name) || "";
      dialogDescription.value = (data && data.description) || "";
      dialogColor.value = (data && data.color) || "#5F7A3D";
      if (mode === "create") {
        dialogTitle.textContent = "新建文集";
      } else if (mode === "rename") {
        dialogTitle.textContent = "修改《" + ((data && data.name) || "") + "》";
      } else {
        dialogTitle.textContent = "删除《" + ((data && data.name) || "") + "》？";
        dialogNote.textContent = "只有还没有文章的自定义文集可以删除。如果仍有文章，请先在文稿归属里改到其他文集。";
      }
      dialogSave.textContent = mode === "delete" ? "确认删除" : "保存";
      dialogSave.classList.toggle("danger", mode === "delete");
      dialog.showModal();
      if (mode !== "delete") {
        dialogName.focus();
        dialogName.select();
      }
    }

    $$("[data-collection-for]").forEach((pick) => {
      pick.dataset.previous = pick.value;
      pick.addEventListener("change", async () => {
        const row = pick.closest("[data-manage-row]");
        const status = row ? $("[data-collection-status]", row) : null;
        const current = row ? $("[data-collection-current]", row) : null;
        pick.disabled = true;
        if (status) {
          status.className = "manage-status";
          status.textContent = "保存中…";
        }
        try {
          const data = await adminPost("/admin/collection", {
            article_id: Number(pick.dataset.collectionFor),
            collection: pick.value,
          });
          pick.value = data.manual ? data.code : "auto";
          pick.dataset.previous = pick.value;
          if (current) {
            const source = data.manual
              ? "人工"
              : "自动 " + Math.round(Number(data.confidence || 0) * 100) + "%";
            current.textContent = "当前：" + data.name + "（" + source + "）";
          }
          if (status) {
            status.classList.add("ok");
            status.textContent = "已保存";
          }
        } catch (error) {
          pick.value = pick.dataset.previous || "auto";
          if (status) {
            status.classList.add("error");
            status.textContent = error.message;
          }
        } finally {
          pick.disabled = false;
        }
      });
    });

    $$("[data-collection-new]").forEach((button) => {
      button.addEventListener("click", () => openCollectionDialog("create", {}));
    });
    $$("[data-collection-rename]").forEach((button) => {
      button.addEventListener("click", () => openCollectionDialog("rename", {
        code: button.dataset.collectionRename,
        name: button.dataset.name,
        description: button.dataset.description,
        color: button.dataset.color,
      }));
    });
    $$("[data-collection-delete]").forEach((button) => {
      button.addEventListener("click", () => openCollectionDialog("delete", {
        code: button.dataset.collectionDelete,
        name: button.dataset.name,
      }));
    });
    if (dialogCancel) {
      dialogCancel.addEventListener("click", () => dialog.close());
    }
    if (dialogSave) {
      dialogSave.addEventListener("click", async () => {
        dialogSave.disabled = true;
        setDialogMessage("正在保存…");
        try {
          if (dialogMode === "delete") {
            await adminPost("/admin/collection/delete", { code: dialogCode });
          } else {
            const payload = {
              name: dialogName.value,
              description: dialogDescription.value,
              color: dialogColor.value,
            };
            if (dialogMode === "create") {
              await adminPost("/admin/collection/create", payload);
            } else {
              payload.code = dialogCode;
              await adminPost("/admin/collection/update", payload);
            }
          }
          window.location.reload();
        } catch (error) {
          setDialogMessage("保存失败：" + error.message, true);
          dialogSave.disabled = false;
        }
      });
    }
  }

  /* ---------- 采集管理 ---------- */
  if (!document.body.classList.contains("admin")) return;

  const logEl = $("#admin-log");
  const stateEl = $("#admin-state");
  const actionButtons = $$("[data-action]");
  const actionPaths = {
    "sync-quick": ["/admin/sync", { mode: "quick" }],
    "sync-full": ["/admin/sync", { mode: "full" }],
    "topics": ["/admin/topics", {}],
    "insights": ["/admin/insights", {}],
    "export": ["/admin/export", {}],
    "backup": ["/admin/backup", {}],
  };
  let wasRunning = false;
  let finished = false;

  function appendLog(message) {
    if (!logEl) return;
    const stamp = new Date().toLocaleTimeString("zh-CN", { hour12: false });
    logEl.textContent += "\n[" + stamp + "] " + message;
    logEl.scrollTop = logEl.scrollHeight;
  }

  function setBusy(busy) {
    actionButtons.forEach((button) => {
      button.disabled = busy;
    });
  }

  function updateState(data) {
    if (!stateEl) return;
    const running = data.state === "running";
    stateEl.className = "admin-state " + (running ? "running" : "idle");
    stateEl.innerHTML = "";
    const dot = document.createElement("i");
    stateEl.appendChild(dot);
    stateEl.appendChild(document.createTextNode(running ? "正在运行" : "空闲"));
    setBusy(running);
  }

  function updateLog(lines) {
    if (!logEl || !Array.isArray(lines)) return;
    const text = lines.join("\n");
    if (logEl.textContent === text) return;
    const atBottom = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 24;
    logEl.textContent = text || "等待操作…";
    if (atBottom) logEl.scrollTop = logEl.scrollHeight;
  }

  async function poll() {
    if (finished) return;
    try {
      const response = await fetch("/admin/status", {
        cache: "no-store",
        headers: { "X-GM-Admin": "1" },
      });
      if (response.ok) {
        const data = await response.json();
        updateLog(data.logs || []);
        updateState(data);
        if (wasRunning && data.state === "idle") {
          finished = true;
          window.setTimeout(() => window.location.reload(), 450);
          return;
        }
        wasRunning = data.state === "running";
      }
    } catch (error) {
      /* 网络短暂不可用时继续轮询 */
    }
    window.setTimeout(poll, 2000);
  }

  actionButtons.forEach((button) => {
    button.addEventListener("click", async () => {
      const action = button.dataset.action;
      const entry = actionPaths[action];
      if (!entry) return;
      setBusy(true);
      appendLog("正在提交：" + button.textContent.trim() + "…");
      try {
        await adminPost(entry[0], entry[1]);
        wasRunning = true;
      } catch (error) {
        appendLog("操作失败：" + error.message);
        setBusy(false);
      }
    });
  });

  const pasteForm = $("#paste-form");
  if (pasteForm) {
    const submit = pasteForm.querySelector("button[type=submit]");
    const messageEl = $("#paste-msg");
    function setMessage(text, kind) {
      if (!messageEl) return;
      messageEl.textContent = text;
      messageEl.dataset.kind = kind || "";
    }
    pasteForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const fields = pasteForm.elements;
      const payload = {
        title: (fields.title.value || "").trim(),
        pubdate: fields.pubdate.value || "",
        author: (fields.author.value || "").trim(),
        url: (fields.url.value || "").trim(),
        collection: fields.collection ? fields.collection.value : "",
        content: fields.content.value || "",
      };
      if (!payload.content.trim()) {
        setMessage("请先粘贴文章正文。", "error");
        fields.content.focus();
        return;
      }
      submit.disabled = true;
      setMessage("正在导入正文并更新专题…", "busy");
      appendLog("正在导入粘贴的正文…");
      try {
        const data = await adminPost("/admin/paste", payload);
        const labels = { "new": "新增", "updated": "更新",
                         "unchanged": "内容未变化" };
        const label = labels[data.status] || "导入";
        const topics = data.topics && data.topics.mentions
          ? "，专题提及 " + data.topics.mentions + " 条" : "";
        const aligned = data.existing_matched
          ? "，已对齐已有文章"
          : (data.album_matched ? "，已对齐合集条目" : "");
        const collection = data.collection && data.collection.name
          ? "，文集：" + data.collection.name +
            (data.collection.manual ? "（人工）" : "（自动）")
          : "";
        const text = "已" + label + "《" + data.title + "》：" +
          data.chars + " 字，" + data.paragraphs + " 段" + topics +
          collection + aligned;
        appendLog(text);
        fields.content.value = "";
        fields.title.value = "";
        if (data.warning) {
          setMessage(data.warning, "warn");
          submit.disabled = false;
        } else {
          setMessage(text + "。正在刷新页面…", "success");
          window.setTimeout(() => window.location.reload(), 900);
        }
      } catch (error) {
        setMessage("导入失败：" + error.message, "error");
        appendLog("粘贴导入失败：" + error.message);
        submit.disabled = false;
      }
    });
  }

  const manualForm = $("#manual-form");
  if (manualForm) {
    const textarea = manualForm.querySelector("textarea");
    const submit = manualForm.querySelector("button[type=submit]");
    manualForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const urls = (textarea.value || "").trim();
      if (!urls) {
        appendLog("请先粘贴至少一个公众号文章链接。");
        return;
      }
      submit.disabled = true;
      try {
        const data = await adminPost("/admin/manual", { urls });
        textarea.value = "";
        appendLog("已登记 " + data.registered + " 个链接" +
          (data.sync_started ? "，正在抓取…" : "，任务结束后会自动抓取。"));
        if (data.sync_started) wasRunning = true;
      } catch (error) {
        appendLog("导入失败：" + error.message);
      } finally {
        submit.disabled = false;
      }
    });
  }

  poll();
})();

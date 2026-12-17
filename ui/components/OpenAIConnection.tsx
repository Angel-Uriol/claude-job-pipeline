"use client";

import { useEffect, useState } from "react";
import { api, type ChatGPTLogin } from "@/lib/api";
import type { SetupStatus } from "@/lib/types";

const INPUT = "w-full rounded-lg border border-slate-300 bg-transparent p-2 dark:border-slate-700";
const BTN = "rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50";

export default function OpenAIConnection({ status, onError, onDone, onRefresh }: {
  status: SetupStatus;
  onError: (message: string | null) => void;
  onDone: () => void;
  onRefresh: () => Promise<unknown>;
}) {
  const [mode, setMode] = useState<"chatgpt" | "openai_api">(status.auth.mode === "openai_api" ? "openai_api" : "chatgpt");
  const [key, setKey] = useState("");
  const [model, setModel] = useState(status.auth.openai_model);
  const [fastModel, setFastModel] = useState(status.auth.openai_fast_model);
  const [models, setModels] = useState<{ id: string; name: string }[]>([]);
  const [accounts, setAccounts] = useState<{ id: string; label: string; connected: boolean }[]>([]);
  const [account, setAccount] = useState("");
  const [login, setLogin] = useState<ChatGPTLogin | null>(null);
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState("");

  useEffect(() => {
    void api.openaiAccounts().then((value) => {
      setAccounts(value.accounts);
      setAccount(value.active);
    }).catch((e: Error) => onError(e.message));
  }, [onError]);

  useEffect(() => {
    if (login?.state !== "running") return;
    const poll = setInterval(() => {
      void api.openaiLoginStatus().then(async (value) => {
        setLogin(value);
        if (value.state === "done") {
          const saved = await api.openaiAccounts();
          setAccounts(saved.accounts);
          setAccount(value.account_id);
        }
      }).catch((e: Error) => onError(e.message));
    }, 1500);
    return () => clearInterval(poll);
  }, [login?.state, onError]);

  async function action(fn: () => Promise<void>) {
    setBusy(true);
    onError(null);
    try { await fn(); } catch (e) { onError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
    <h2 className="text-lg font-semibold">Connect ChatGPT / OpenAI</h2>
    <label className="block text-sm">Connection
      <select className={`${INPUT} mt-1`} value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
        <option value="chatgpt">Sign in with ChatGPT — use my plan</option>
        <option value="openai_api">OpenAI API key — billed separately</option>
      </select>
    </label>
    {mode === "chatgpt" ? <>
      <p className="text-sm text-slate-500">Authorize this local app to use your ChatGPT plan. Available models and limits depend on your account.</p>
      <label className="block text-sm">ChatGPT account or workspace
        <select className={`${INPUT} mt-1`} value={account} onChange={(e) => setAccount(e.target.value)}>
          <option value="">Add an account or workspace</option>
          {accounts.map((a) => <option key={a.id} value={a.id}>{a.label}{a.connected ? "" : " (signed out)"}</option>)}
        </select>
      </label>
      <button className={BTN} disabled={busy || login?.state === "running"} onClick={() => void action(async () => {
        const value = await api.openaiLogin(account);
        setLogin(value);
        if (value.auth_url) window.open(value.auth_url, "_blank", "noopener,noreferrer");
      })}>Continue with ChatGPT</button>
      {login?.state === "running" && <div className="space-x-3 text-sm">
        <a href={login.auth_url} target="_blank" rel="noreferrer" className="underline">Open sign-in page</a>
        <button onClick={() => void action(async () => setLogin(await api.openaiCancel()))}>Cancel sign-in</button>
      </div>}
      {login?.message && <p role="status" className="text-sm">{login.message}</p>}
      {status.auth.mode === "chatgpt" && status.auth.connected && <button className="text-sm underline" disabled={busy} onClick={() => void action(async () => {
        const value = await api.openaiLogout();
        setDetail(value.detail);
        await onRefresh();
        setAccounts((await api.openaiAccounts()).accounts);
      })}>Sign out of the active ChatGPT account</button>}
    </> : <label className="block text-sm">OpenAI API key
      <input type="password" autoComplete="off" className={`${INPUT} mt-1`} value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste a key, or leave blank to use your saved key" />
    </label>}
    <label className="block text-sm">Model for scoring, documents, research and Jobi
      <input className={`${INPUT} mt-1`} list="openai-models" value={model} onChange={(e) => setModel(e.target.value)} />
    </label>
    <label className="block text-sm">Fast model for parsing and screening (optional)
      <input className={`${INPUT} mt-1`} list="openai-models" value={fastModel} onChange={(e) => setFastModel(e.target.value)} placeholder="Use the model above" />
    </label>
    <datalist id="openai-models">{models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</datalist>
    <div className="flex flex-wrap gap-3">
      <button className={BTN} disabled={busy || !model.trim() || login?.state === "running"} onClick={() => void action(async () => {
        const result = await api.setupAuth(mode, key, "", { model, fast_model: fastModel, account_id: account });
        if (!result.ok) throw new Error(result.detail);
        setKey("");
        setDetail(result.detail);
        await onRefresh();
        onDone();
      })}>{busy ? "Working…" : "Test and use this connection"}</button>
      <button className="text-sm underline" disabled={busy || (mode === "chatgpt" && !account)} onClick={() => void action(async () => {
        const available = (await api.openaiModels(mode, key, account)).models;
        setModels(available);
        if (available.length && !available.some((m) => m.id === model)) setModel(available[0].id);
      })}>Load available models</button>
    </div>
    <div className="space-y-2 border-t border-slate-200 pt-4 text-sm dark:border-slate-700">
      <h3 className="font-semibold">Browser search</h3>
      <p>OpenAI runs a separate, read-only Chrome session for public careers pages. It does not use your signed-in Chrome tabs or the ChatGPT extension. Sites requiring login or form submissions may be unavailable.</p>
      <button className="underline" disabled={busy} onClick={() => void action(async () => setDetail((await api.openaiBrowser()).detail))}>Test Chrome</button>
      <p>Dollar estimates are unavailable. Manage limits in <a className="underline" href={mode === "chatgpt" ? "https://chatgpt.com/settings/usage" : "https://platform.openai.com/usage"} target="_blank" rel="noreferrer">your account usage settings</a>. The app cannot enforce a dollar budget for OpenAI in stop mode.</p>
    </div>
    {detail && <p role="status" className="text-sm">{detail}</p>}
  </section>;
}

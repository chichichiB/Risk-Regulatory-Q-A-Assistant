import { useEffect, useRef, useState } from "react";
import { ask, fetchReadiness } from "./api.js";
import { DOCUMENTS, EXAMPLE_QUESTIONS } from "./corpus.js";
import Message from "./components/Message.jsx";
import Composer from "./components/Composer.jsx";

let nextId = 1;

export default function App() {
  const [messages, setMessages] = useState([]);
  const [pending, setPending] = useState(false);
  const [readiness, setReadiness] = useState(null);
  const [authority, setAuthority] = useState("");
  const [asOf, setAsOf] = useState("");
  const [responseLanguage, setResponseLanguage] = useState("");
  const abortRef = useRef(null);
  const endRef = useRef(null);

  const checkReady = () => {
    const ctrl = new AbortController();
    fetchReadiness(ctrl.signal).then(setReadiness).catch(() => {});
    return () => ctrl.abort();
  };
  useEffect(checkReady, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, pending]);

  async function send(question) {
    const userMsg = { id: nextId++, role: "user", text: question, authority, asOf };
    setMessages((m) => [...m, userMsg]);
    setPending(true);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const result = await ask({ question, authority, asOf, responseLanguage }, ctrl.signal);
      setMessages((m) => [...m, { id: nextId++, role: "assistant", result }]);
    } catch (err) {
      if (err.name !== "AbortError") throw err;
      setMessages((m) => [...m, { id: nextId++, role: "assistant", cancelled: true }]);
    } finally {
      abortRef.current = null;
      setPending(false);
    }
  }

  const stop = () => abortRef.current?.abort();
  const clear = () => setMessages([]);

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <h1>Risk Regulatory Q&amp;A</h1>
          <p>Cited answers over a frozen OSFI / Basel corpus</p>
        </div>

        <section>
          <h2>Service</h2>
          <ReadyBadge readiness={readiness} onRetry={checkReady} />
        </section>

        <section>
          <h2>Corpus</h2>
          <ul className="docs">
            {Object.entries(DOCUMENTS).map(([id, d]) => (
              <li key={id}>
                <span className={`tag tag-${d.authority.toLowerCase()}`}>{d.code}</span>
                <span>{d.title}</span>
              </li>
            ))}
          </ul>
        </section>

        <p className="disclaimer">
          Technical demonstration only. Not advice about any institution's regulatory obligations.
        </p>
      </aside>

      <main className="chat">
        <header className="chat-header">
          <span>{messages.length ? `${Math.ceil(messages.length / 2)} question(s)` : "New conversation"}</span>
          <button className="ghost" onClick={clear} disabled={!messages.length || pending}>Clear</button>
        </header>

        <div className="messages">
          {messages.length === 0 && (
            <div className="empty">
              <h2>Ask about the {Object.keys(DOCUMENTS).length} frozen documents</h2>
              <p>Each question is answered independently. Answers cite exact pages, or the assistant declines.</p>
              <div className="examples">
                {EXAMPLE_QUESTIONS.map((q) => (
                  <button key={q} onClick={() => send(q)} disabled={pending}>{q}</button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) => <Message key={m.id} message={m} />)}
          {pending && (
            <div className="msg assistant">
              <div className="bubble thinking">
                <span className="dots"><i /><i /><i /></span>
                Retrieving evidence and verifying claims…
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        <Composer
          pending={pending}
          onSend={send}
          onStop={stop}
          authority={authority}
          setAuthority={setAuthority}
          asOf={asOf}
          setAsOf={setAsOf}
          responseLanguage={responseLanguage}
          setResponseLanguage={setResponseLanguage}
        />
      </main>
    </div>
  );
}

function ReadyBadge({ readiness, onRetry }) {
  if (!readiness) return <div className="ready checking">Checking…</div>;
  return (
    <div className={`ready ${readiness.ready ? "ok" : "down"}`}>
      <div className="ready-row">
        <span className="dot" />
        {readiness.ready ? "Ready" : "Not ready"}
        <button className="ghost small" onClick={onRetry}>Recheck</button>
      </div>
      {!readiness.ready && readiness.reasons?.length > 0 && (
        <ul>{readiness.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      )}
    </div>
  );
}

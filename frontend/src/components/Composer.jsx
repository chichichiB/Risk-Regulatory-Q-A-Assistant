import { useState } from "react";

const MAX_LEN = 2000; // AskRequest.question max_length

export default function Composer({ pending, onSend, onStop, authority, setAuthority, asOf, setAsOf, responseLanguage, setResponseLanguage }) {
  const [text, setText] = useState("");
  const trimmed = text.trim();

  function submit(e) {
    e.preventDefault();
    if (!trimmed || pending) return;
    onSend(trimmed);
    setText("");
  }

  function onKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
  }

  return (
    <form className="composer" onSubmit={submit}>
      <div className="filters">
        <label>
          Answer language
          <select value={responseLanguage} onChange={(e) => setResponseLanguage(e.target.value)} disabled={pending}>
            <option value="">Follow question</option>
            <option value="en">English</option>
            <option value="fr">Français</option>
          </select>
        </label>
        <label>
          Authority
          <select value={authority} onChange={(e) => setAuthority(e.target.value)} disabled={pending}>
            <option value="">Auto-detect</option>
            <option value="OSFI">OSFI</option>
            <option value="BCBS">BCBS (Basel)</option>
            <option value="comparison">Comparison</option>
          </select>
        </label>
        <label>
          As of
          <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} disabled={pending} />
        </label>
        {asOf && <button type="button" className="ghost small" onClick={() => setAsOf("")}>Clear date</button>}
      </div>
      <div className="input-row">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ask in English or French about E-21, B-10, B-13, Corporate Governance or SRP30…"
          maxLength={MAX_LEN}
          rows={2}
          aria-label="Question"
        />
        {pending ? (
          <button type="button" className="stop" onClick={onStop}>Stop</button>
        ) : (
          <button type="submit" className="send" disabled={!trimmed}>Ask</button>
        )}
      </div>
      <div className="hint">
        Enter to send · Shift+Enter for a new line
        {text.length > MAX_LEN * 0.8 && <span> · {text.length}/{MAX_LEN}</span>}
      </div>
    </form>
  );
}

import { useState } from "react";
import { DOCUMENTS, STATUS_LABELS } from "../corpus.js";

export default function Message({ message }) {
  if (message.role === "user") {
    return (
      <div className="msg user">
        <div className="bubble">
          {message.text}
          {(message.authority || message.asOf) && (
            <div className="meta">
              {message.authority && <span>{message.authority}</span>}
              {message.asOf && <span>as of {message.asOf}</span>}
            </div>
          )}
        </div>
      </div>
    );
  }
  if (message.cancelled) {
    return <div className="msg assistant"><div className="bubble muted">Request cancelled.</div></div>;
  }
  return <AssistantAnswer result={message.result} />;
}

function AssistantAnswer({ result }) {
  const [active, setActive] = useState(null);
  const answered = result.status === "answered";
  // Number citations in the order the API returned them.
  const index = new Map(result.citations.map((c, i) => [c.passage_id, i + 1]));

  return (
    <div className="msg assistant">
      <div className="bubble">
        <span className={`status status-${result.status}`}>{STATUS_LABELS[result.status] ?? result.status}</span>

        {answered ? (
          <div className="claims">
            {result.claims.map((claim, i) => (
              <p key={i}>
                {claim.text}{" "}
                {claim.citation_ids.map((cid) => (
                  <button
                    key={cid}
                    className={`cite ${active === cid ? "active" : ""}`}
                    onClick={() => setActive(active === cid ? null : cid)}
                    title={cid}
                  >
                    {index.get(cid) ?? "?"}
                  </button>
                ))}
              </p>
            ))}
          </div>
        ) : (
          <p className="reason">{result.reason || "The assistant declined to answer."}</p>
        )}

        {result.citations.length > 0 && (
          <div className="sources">
            <h3>Sources</h3>
            {result.citations.map((c) => (
              <Citation
                key={c.passage_id}
                n={index.get(c.passage_id)}
                citation={c}
                open={active === c.passage_id}
                onToggle={() => setActive(active === c.passage_id ? null : c.passage_id)}
              />
            ))}
          </div>
        )}

        {result.trace_id && (
          <div className="footer">
            trace {result.trace_id.slice(0, 12)}
            {result.corpus_release && <> · release {result.corpus_release.slice(0, 12)}</>}
            {result.provider_calls > 0 && <> · {result.provider_calls} model call(s)</>}
          </div>
        )}
      </div>
    </div>
  );
}

function Citation({ n, citation: c, open, onToggle }) {
  const doc = DOCUMENTS[c.doc_id];
  const page = c.printed_page_label ? `p. ${c.printed_page_label}` : `PDF p. ${c.pdf_page_index}`;
  return (
    <div className={`citation ${open ? "open" : ""}`}>
      <button className="citation-head" onClick={onToggle} aria-expanded={open}>
        <span className="cite static">{n}</span>
        <span className={`tag tag-${c.authority.toLowerCase()}`}>{doc?.code ?? c.doc_id}</span>
        <span className="citation-title">
          {c.section_heading || doc?.title || c.doc_id}
          {c.paragraph_label && <> · ¶ {c.paragraph_label}</>}
        </span>
        <span className="page">{page}</span>
      </button>
      {open && (
        <div className="citation-body">
          <blockquote>{c.text}</blockquote>
          <a href={`${c.pdf_url}#page=${c.pdf_page_index}`} target="_blank" rel="noreferrer">
            Open official PDF at page {c.pdf_page_index} ↗
          </a>
        </div>
      )}
    </div>
  );
}

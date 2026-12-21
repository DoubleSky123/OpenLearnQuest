import { useState, useRef, useEffect } from "react";
import { streamTutorChat, emotionApi, tutorApi } from "../services/api";
import { useEmotion } from "../contexts/EmotionContext";
import { buildGreeting, openingKey, openingMessage, OPENING_PREFIX } from "../services/tutorOpener";

/**
 * Floating Socratic tutor chat panel.
 *
 * Props:
 *   questionTitle  – e.g. "Insert at Head"
 *   operation      – e.g. "insert-head"
 *   yourAnswer     – string[] of code lines the student assembled
 *   correctAnswer  – string[] of correct code lines (never shown to student)
 *   errorCount     – how many wrong attempts so far
 *   onClose        – callback to hide the panel
 *
 * Opening the chat while solving asks the MODEL for the first message
 * (services/tutorOpener.js openingMessage → the server's [OPENING TURN]): it
 * explains first and then asks one question, instead of a fixed question that
 * bounced the student's problem back to them (professor, 2026-12-20). Reopening
 * on the same board situation (`openedFor` === openingKey(boardFocus)) just
 * shows the conversation; a new situation gets a new opening turn. The fixed
 * buildGreeting is only the fallback when the model can't be reached, and the
 * reviewing greeting (the analysis card's question is already in the box).
 */
export default function TutorChat({
  sessionId,
  questionTitle,
  operation,
  questionType = null,
  yourAnswer = [],
  correctAnswer = [],
  errorCount = 0,
  errorDiagnosis = null,
  boardNote = null,      // one-line "where the student is right now" from the board
  boardFocus = null,     // structured form of the same — anchors the opening message
  answerRun = null,      // their wrong answer as code + their board: the server runs it for the tutor
  initialMessages = null,
  initialInput = null,   // pre-typed question (e.g. the analysis card's "Consider")
  phase = "solving",     // "reviewing" once the answer is on screen — lets the tutor explain it
  finalHint = false,     // scaffold level 4: the tutor may state the answer for the current step
  finalHintStep = null,  // {stepNo, answer} the FinalHintCard shows — the server guard allows exactly this
  questionId = null,     // q.id — joins tutor telemetry to the question attempt
  openedFor = null,      // openingKey of the board situation the last opening turn was written for
  onOpened = null,       // (key) => void — an opening turn for this situation is now in the conversation
  onClose,
}) {
  const { setEmotion } = useEmotion();
  const greeting = buildGreeting({ phase, questionTitle, questionType, boardFocus });
  const fallback = { role: "assistant", content: greeting, fixed: true };
  const [messages, setMessages] = useState(initialMessages ?? []);
  const [input, setInput] = useState(initialInput ?? "");
  // an opening turn may follow the history restore: show the typing dots meanwhile
  const mayOpen = phase === "solving" && !initialInput && !!sessionId;
  const [streaming, setStreaming] = useState(mayOpen);
  const [streamingText, setStreamingText] = useState("");
  const bottomRef = useRef(null);
  const cancelRef = useRef(null);
  const inputRef = useRef(null);
  const accumulatedRef = useRef("");

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingText]);

  function sendMessage(text) {
    if (!text.trim() || streaming) return;
    exchange(messages, text.trim());
  }

  /**
   * One turn. `opening` (an openingKey) = the game's opening turn: the student
   * typed nothing, so nothing of theirs is shown or put back, no emotion is read
   * from it, and if the model can't be reached the fixed greeting stands in.
   */
  function exchange(history, text, { opening = null } = {}) {
    const updated = [...history, { role: "user", content: text }];
    setMessages(updated);
    if (!opening) setInput("");
    setStreaming(true);
    setStreamingText("");
    accumulatedRef.current = "";
    let noticed = false;
    const fail = () => {
      // the opening turn never reached the tutor: show the fixed greeting instead
      setMessages(history.length ? history : [fallback]);
      setStreamingText("");
      setStreaming(false);
    };

    cancelRef.current = streamTutorChat(
      {
        session_id:      sessionId,   // conversation memory key (backend persists by it)
        question_title:  questionTitle,
        question_id:     questionId,
        operation,
        question_type:   questionType,
        your_answer:     yourAnswer,
        board_note:      boardNote,
        board_phase:     boardFocus?.kind ?? null,
        answer_run:      answerRun,
        correct_answer:  correctAnswer,
        error_count:     errorCount,
        // legacy fallback (the DB history is authoritative); the server keeps the last 40 anyway
        messages:        history.filter(m => m.role !== "notice" && !m.fixed).slice(-40),
        // The fixed fallback greeting is built here and never stored, so the tutor
        // would not know what the student is replying to: send it with the first message.
        opener:          history.length === 1 && history[0].fixed ? history[0].content : null,
        user_message:    text,
        error_diagnosis: history.length === 0 ? errorDiagnosis : null,
        phase,
        final_hint:      finalHint,
        final_hint_step: finalHint && finalHintStep
          ? { stepNo: finalHintStep.stepNo, answer: finalHintStep.answer }
          : null,
      },
      (token) => {
        accumulatedRef.current += token;
        setStreamingText(accumulatedRef.current);
      },
      () => {
        const finalText = accumulatedRef.current;
        accumulatedRef.current = "";
        if (noticed || !finalText) {
          // a notice or an error ended the turn: there is no tutor reply to add
          if (opening && !noticed) { fail(); return; }
          setStreamingText("");
          setStreaming(false);
          return;
        }
        setMessages((m) => {
          const next = [...m, { role: "assistant", content: finalText }];
          // Infer emotion from chat text after each exchange (LLM, async).
          // question_title makes the backend read the persisted conversation.
          // Not after an opening turn: the student has said nothing yet.
          if (sessionId && !opening) {
            emotionApi.inferChat(sessionId, next, questionTitle)
              .then(res => setEmotion(res.emotion, 'chat'))   // 'chat': never moves the final hint
              .catch(e => console.warn('[inferChat failed]', e));
          }
          return next;
        });
        if (opening) onOpened?.(opening);
        setStreamingText("");
        setStreaming(false);
      },
      (err) => {
        if (opening) { fail(); return; }
        setMessages((m) => [
          ...m,
          { role: "assistant", content: `⚠️ Tutor unavailable: ${err}` },
        ]);
        setStreaming(false);
        setStreamingText("");
      },
      (notice) => {
        // e.g. rate limited: the message never reached the tutor (not stored), so
        // take it back out of the chat and put it in the box to send again later
        noticed = true;
        if (opening) { fail(); return; }
        setMessages((m) => [...m.slice(0, -1), { role: "notice", content: notice }]);
        setInput(text);
      }
    );
  }

  // Once per open of the panel (it mounts when opened): restore the conversation,
  // then open with a model turn if this board situation has none yet.
  useEffect(() => {
    inputRef.current?.focus();
    let alive = true;
    // Restore the persisted conversation for this question (memory survives close/reopen)
    const restore = sessionId && questionTitle
      ? tutorApi.getHistory(sessionId, questionTitle)
          .then((h) => h.messages ?? [])
          .catch((e) => { console.warn("[tutor history restore failed]", e); return []; })
      : Promise.resolve([]);
    restore.then((restored) => {
      if (!alive) return;
      const history = restored.length ? restored : (initialMessages ?? []);
      if (restored.length) setMessages(restored);
      const key = openingKey(boardFocus);
      if (mayOpen && (history.length === 0 || key !== openedFor)) {
        exchange(history, openingMessage(boardFocus), { opening: key });
        return;
      }
      setStreaming(false);
      if (history.length === 0) setMessages([fallback]);
    });
    // Cancel any in-flight stream when the component unmounts
    return () => { alive = false; cancelRef.current?.(); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function handleSubmit(e) {
    e.preventDefault();
    sendMessage(input);
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(input); }
  }

  return (
    // full viewport height, wider, larger type (teacher feedback: the panel was too small to read)
    <div className="fixed top-4 bottom-4 right-4 w-[32rem] max-w-[calc(100vw-2rem)] flex flex-col bg-white rounded-2xl shadow-2xl border border-gray-200 z-[60] overflow-hidden">

      {/* Header */}
      <div className="flex items-center gap-3 px-5 py-3.5 bg-gradient-to-r from-indigo-600 to-violet-600 shrink-0">
        <div className="w-10 h-10 rounded-full bg-white/20 flex items-center justify-center text-xl">🧑‍🏫</div>
        <div className="flex-1 min-w-0">
          <p className="text-white font-semibold text-lg">Algorithm Tutor</p>
          <p className="text-white/70 text-sm truncate">{questionTitle}</p>
        </div>
        <button
          onClick={onClose}
          className="text-white/60 hover:text-white transition-colors text-2xl leading-none"
        >
          ×
        </button>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4 min-h-0">
        {messages
          .filter(m => !(m.role === "user" && m.content.startsWith(OPENING_PREFIX)))
          .map((msg, i) => (
            <Bubble key={i} role={msg.role} content={msg.content} />
          ))}
        {streamingText && <Bubble role="assistant" content={streamingText} streaming />}
        {streaming && !streamingText && (
          <div className="flex gap-1 px-3 py-2">
            <span className="w-2 h-2 bg-indigo-400 rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
            <span className="w-2 h-2 bg-indigo-400 rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
            <span className="w-2 h-2 bg-indigo-400 rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <form onSubmit={handleSubmit} className="shrink-0 border-t border-gray-100 flex gap-2 px-4 py-3">
        <textarea
          ref={inputRef}
          rows={1}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          maxLength={4000}
          placeholder="Ask tutor... (Enter to send)"
          className="flex-1 resize-none rounded-xl border border-gray-200 px-3.5 py-2.5 text-base focus:outline-none focus:ring-2 focus:ring-indigo-300 bg-gray-50"
          disabled={streaming}
        />
        <button
          type="submit"
          disabled={streaming || !input.trim()}
          className="shrink-0 w-11 h-11 rounded-xl bg-indigo-600 text-white text-lg flex items-center justify-center hover:bg-indigo-700 disabled:opacity-40 transition-colors"
        >
          ↑
        </button>
      </form>
    </div>
  );
}

const YT_REGEX = /https?:\/\/(?:www\.)?youtube\.com\/watch\?v=[A-Za-z0-9_-]+/g;

function renderContent(text) {
  const parts = [];
  let last = 0;
  let m;
  YT_REGEX.lastIndex = 0;
  while ((m = YT_REGEX.exec(text)) !== null) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const url = m[0];
    parts.push(
      <a
        key={m.index}
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1.5 bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-1.5 my-1 text-sm font-semibold hover:bg-red-100 transition-colors no-underline"
        style={{ display: 'inline-flex' }}
      >
        <span style={{ fontSize: 13 }}>▶</span>
        Watch on YouTube ↗
      </a>
    );
    last = m.index + url.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

function Bubble({ role, content, streaming }) {
  if (role === "notice") {
    return <p className="text-center text-sm italic text-gray-500 px-6">{content}</p>;
  }
  const isUser = role === "user";
  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-base leading-relaxed whitespace-pre-wrap ${
          isUser
            ? "bg-indigo-600 text-white rounded-br-sm"
            : "bg-gray-100 text-gray-800 rounded-bl-sm"
        } ${streaming ? "opacity-90" : ""}`}
      >
        {isUser ? content : renderContent(content)}
        {streaming && <span className="inline-block w-1 h-4 bg-indigo-400 ml-0.5 animate-pulse rounded" />}
      </div>
    </div>
  );
}

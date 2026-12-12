// Exercise the actual browser stream reader without a browser dependency.
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const test = require("node:test");
const source = fs.readFileSync(require.resolve("../web/app.js"), "utf8");
const sandbox = {TextDecoder, currentTaskId: "test", messagesNode: {}};
vm.runInNewContext(source.slice(source.indexOf("const terminal ="), source.indexOf("async function approval(")), sandbox);

function read(events, message) {
  const frames = events.map(event => "data: " + JSON.stringify(event) + "\r\n\r\n").join("");
  const stream = new ReadableStream({
    start(controller) {
      for (const byte of new TextEncoder().encode(frames)) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
  return sandbox.consumeStream(new Response(stream), message);
}

function view() {
  return {content: {textContent: ""}, progress: {dataset: {}, classList: {remove() {}}}};
}

test("only a desktop care event can populate the local review", async () => {
  const reports = [];
  sandbox.renderCare = (section, data) => reports.push([section, data.preview]);
  sandbox.careElement = () => ({addEventListener() {}});
  for (const kind of ["chat", "desktop"]) {
    const msg = view();
    msg.content.after = () => {};
    await read([
      {type: "accepted", seq: 1, request_id: "test", kind},
      {type: "care", seq: 2, section: "storage_review", report: {preview: kind}},
      {type: "done", seq: 3, state: "completed"},
    ], msg);
  }
  assert.deepEqual(reports, [["storage_review", "desktop"]]);
});

test("UTF-8, duplicate updates and immutable first terminal event", async () => {
  const message = view();
  await read([
    {type: "accepted", seq: 1, request_id: "test", position: 2},
    {type: "delta", seq: 2, text: "नमस्ते"},
    {type: "delta", seq: 2, text: "duplicate"},
    {type: "done", seq: 3, state: "completed"},
    {type: "done", seq: 4, state: "cancelled"},
  ], message);
  assert.equal(message.content.textContent, "नमस्ते");
  assert.equal(message.progress.dataset.state, "completed");
});

test("out-of-order and truncated streams require reconciliation", async () => {
  await assert.rejects(read([{type: "delta", seq: 2}], view()), /interrupted/);
  await assert.rejects(read([{type: "delta", seq: 1, text: "partial"}], view()), /interrupted/);
});

test("chat completion is distinct from a completed desktop action", async () => {
  const message = view();
  await read([
    {type: "accepted", seq: 1, request_id: "test", kind: "chat"},
    {type: "done", seq: 2, state: "completed"},
  ], message);
  assert.equal(message.progress.textContent, "Response completed");
});

test("Focus uses actual stream events for chat and task states", async () => {
  const phases = [];
  const message = {...view(), phase: name => phases.push(name)};
  const state = await read([
    {type: "accepted", seq: 1, request_id: "test", kind: "chat"},
    {type: "delta", seq: 2, text: "Hello"},
    {type: "done", seq: 3, state: "completed"},
  ], message);
  assert.equal(state, "completed");
  assert.deepEqual(phases, ["Thinking", "Answering"]);
  phases.length = 0;
  assert.equal(await read([
    {type: "accepted", seq: 1, request_id: "test", kind: "desktop"},
    {type: "done", seq: 2, state: "cancelled"},
  ], message), "cancelled");
  assert.deepEqual(phases, ["Working"]);
});

test("Ctrl+Alt+J opens voice from any view once and Alt+M still works in chat", () => {
  let keyDown, toggles = 0, hidden = true;
  const env = {
    live:null,
    document: {
      addEventListener(name, fn) { if (name === "keydown") keyDown = fn; },
      querySelector: () => ({disabled:false}),
    },
    projectDialog:{open:false}, changingChat:false, screenPending:false, voicePhase:"",
    focusToggle:{classList:{contains:() => hidden}},
    setView(name) { assert.equal(name, "chat"); hidden = false; },
    toggleVoiceCapture() { toggles++; }, historyDrawer() {},
  };
  vm.runInNewContext(source.slice(source.indexOf("function jarvisVoiceShortcut()"),
    source.indexOf("async function loadProjects()")), env);
  const chord = {ctrlKey:true, altKey:true, code:"KeyJ", preventDefault() {}};
  keyDown({...chord, repeat:true});
  keyDown({...chord, ctrlKey:false});
  keyDown({...chord, isComposing:true});
  assert.equal(toggles, 0);
  keyDown(chord);
  assert.equal(toggles, 1);
  assert.equal(hidden, false);
  env.voicePhase = "Transcribing";
  env.jarvisVoiceShortcut();
  assert.equal(toggles, 1);
  env.voicePhase = "Listening";
  env.jarvisVoiceShortcut();
  keyDown({...chord, ctrlKey:false, code:"KeyM"});
  assert.equal(toggles, 3);
});

test("voice status only applies the current reviewed draft and never replaces typing", async () => {
  let result = {};
  const voice = {
    voiceSessionId: "a", voicePollTimer: 1, voicePhase: "Starting", lastAppliedVoiceSession: "",
    currentRequest: null, inputNode: {value:"", focus() {}, dispatchEvent() {}}, voiceDraft:false,
    api:async () => result, Event, AbortSignal, showToast() {}, document:{querySelector:()=>({})},
    renderMicrophone(phase) { voice.voicePhase = phase; },
    clearCapture() { voice.voicePollTimer = null; voice.voicePhase = ""; },
  };
  vm.runInNewContext(source.slice(source.indexOf("async function checkVoiceCapture()"),
    source.indexOf('inputLanguage.addEventListener("change"')), voice);
  for (const state of ["listening", "transcribing", "listening"]) {
    result = {state,session_id:"a"};
    await voice.checkVoiceCapture();
  }
  assert.equal(voice.voicePhase, "Transcribing");
  result = {state:"recognized", session_id:"a", result:"Open Notepad"};
  await voice.checkVoiceCapture();
  assert.equal(voice.inputNode.value, "Open Notepad");
  assert.equal(voice.voiceDraft, true);
  for (const session of ["a","b"]) {
    voice.voiceSessionId = "b";
    voice.voicePollTimer = 2;
    voice.inputNode.value = "my draft";
    result = {state:"recognized",session_id:session,result:"Open Calculator"};
    await voice.checkVoiceCapture();
    assert.equal(voice.inputNode.value, "my draft");
  }
});

test("live polling dispatches once, stays responsive during a task and ignores stale replies", async () => {
  let complete, result, paused = 0;
  const sent = [];
  const owner = {id:"session"};
  const env = {
    live:owner, currentRequest:null, activeSpeechButton:null,
    document:{querySelector:() => ({})}, renderPhase(){}, setTimeout(){},
    liveRequest:async () => result,
    pauseLive() { paused++; env.live = null; },
    sendMessage(text) {
      sent.push(text);
      return new Promise(resolve => { complete = resolve; });
    }
  };
  vm.runInNewContext(source.slice(source.indexOf("async function pollLive("),
    source.indexOf("async function startLive(")), env);
  result = {state:"listening", pending:1, next:{text:"first", id:"1"}};
  await env.pollLive(owner);
  await env.pollLive(owner);
  result.next = {text:"second", id:"2"};
  await env.pollLive(owner);
  assert.deepEqual(sent, ["first"]);
  result = {state:"paused", notice:"Paused by voice."};
  await env.pollLive(owner);
  assert.equal(paused, 1);
  complete("cancelled");
  env.live = {id:"new"};
  await env.pollLive(owner);
  assert.equal(paused, 1);
  assert.deepEqual(sent, ["first"]);
});

test("save prompt is single use, scoped and removed on stream end", async () => {
  const calls = [];
  sandbox.AbortSignal = AbortSignal;
  sandbox.api = async (url, options) => calls.push([url, JSON.parse(options.body)]);
  sandbox.document = {createElement(tag) {
    return {tag, children: [], append(child) { this.children.push(child); },
      addEventListener(name, fn) { this[name] = fn; },
      querySelectorAll(type) { return this.children.filter(child => child.tag === type); },
      remove() { this.isConnected = false; }};
  }};
  const event = {type: "confirm_save", request_id: "test", nonce: "one", tabs: 3, modified: 1, seq: 1};
  let panel;
  for (const approve of [true, false, null]) {
    const message = view();
    message.progress.after = node => {
      panel = node;
      node.isConnected = true;
      if (approve === null) return;
      const buttons = node.querySelectorAll("button");
      buttons[approve ? 0 : 1].click();
      buttons[0].click();
    };
    await read([event, {type: "done", seq: 2, state: "cancelled"}], message);
    assert.equal(panel.isConnected, false);
  }
  assert.deepEqual(calls, [true, false].map(approve => [
    "/api/chat/confirm-save", {request_id: "test", nonce: "one", approve},
  ]));
});

test("refresh reconciliation reads status without posting a command", async () => {
  const urls = [];
  sandbox.Date = Date;
  sandbox.AbortSignal = AbortSignal;
  sandbox.api = async (url, options) => {
    urls.push([url, options.method]);
    return {state: "cancelled"};
  };
  const message = view();
  await sandbox.reconcile("test", message);
  assert.deepEqual(urls, [["/api/task?request_id=test", undefined]]);
  assert.equal(message.progress.dataset.state, "cancelled");
});

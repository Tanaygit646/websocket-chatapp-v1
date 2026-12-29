import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Check,
  ChevronDown,
  CircleHelp,
  Compass,
  DoorOpen,
  LockKeyhole,
  MessageCircle,
  Radio,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Users,
  UserPlus,
  X,
} from "lucide-react";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");

const MODES = [
  { id: "global", label: "Direct", icon: Send },
  { id: "room", label: "Rooms", icon: Users },
  { id: "random", label: "Random", icon: Compass },
  { id: "private", label: "Private", icon: LockKeyhole },
  { id: "friends", label: "Friends", icon: UserPlus },
];

const MODE_DETAILS = {
  global: {
    title: "Direct chat",
    subtitle: "Say hello to someone by their chat name.",
    introTitle: <>A conversation<br /><span>starts with hello.</span></>,
    introText: "Send a direct message to anyone connected to the chat.",
    emptyTitle: "Your direct chat starts here",
    emptyText: "Enter the other person’s chat name, connect, and say hello.",
  },
  room: {
    title: "Room chat",
    subtitle: "Find your people in a shared room.",
    introTitle: <>Find your corner<br /><span>of the conversation.</span></>,
    introText: "Drop into a room, meet the people there, and join in.",
    emptyTitle: "A room full of possibilities",
    emptyText: "Choose a room and connect to see who’s around.",
  },
  random: {
    title: "Stranger chat",
    subtitle: "A fresh conversation awaits.",
    introTitle: <>There’s someone<br /><span>new to meet.</span></>,
    introText: "Step outside your usual circle. One stranger, one conversation, and no pressure to be anything but yourself.",
    emptyTitle: "Your next story starts here",
    emptyText: "A good conversation can start with just one hello.",
  },
  private: {
    title: "Private chat",
    subtitle: "A little space for just the two of you.",
    introTitle: <>Good friends make<br /><span>good conversations.</span></>,
    introText: "Catch up one-to-one, with the people you’ve added as friends.",
    emptyTitle: "Choose a friend to begin",
    emptyText: "Select one of your friends from the list to open a private chat.",
  },
  friends: {
    title: "Friends",
    subtitle: "Your people, all in one place.",
    introTitle: <>Keep the good ones<br /><span>a little closer.</span></>,
    introText: "Find your friends, check who’s around, and pick up where you left off.",
    emptyTitle: "Your people are here",
    emptyText: "Add friends and manage requests from your session panel.",
  },
};

const STATUS_COPY = {
  disconnected: "Not connected",
  connecting: "Connecting",
  waiting: "Finding someone",
  connected: "Connected",
  matched: "You’re connected",
  error: "Connection issue",
};

function makeMessage(kind, text, from = "", time) {
  return {
    id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
    kind,
    text,
    from,
    time:
      time ||
      new Intl.DateTimeFormat([], {
        hour: "numeric",
        minute: "2-digit",
      }).format(new Date()),
  };
}

async function apiRequest(path, token, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(data?.detail || `Request failed (${response.status}).`);
  }
  return data;
}

function parseTime(value) {
  if (!value) return undefined;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return undefined;
  return new Intl.DateTimeFormat([], {
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

function App() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [signupUsername, setSignupUsername] = useState("");
  const [isSignupMode, setIsSignupMode] = useState(false);
  const [token, setToken] = useState("");
  const [manualToken, setManualToken] = useState("");
  const [showTokenForm, setShowTokenForm] = useState(false);
  const [loginError, setLoginError] = useState("");
  const [isLoggingIn, setIsLoggingIn] = useState(false);
  const [currentUser, setCurrentUser] = useState(null);
  const [mode, setMode] = useState("random");
  const [status, setStatus] = useState("disconnected");
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [partner, setPartner] = useState(null);
  const [notice, setNotice] = useState("");
  const [helpOpen, setHelpOpen] = useState(false);
  const [clientName, setClientName] = useState("");
  const [recipientName, setRecipientName] = useState("");
  const [roomName, setRoomName] = useState("general");
  const [friendIdInput, setFriendIdInput] = useState("");
  const [friends, setFriends] = useState([]);
  const [incomingRequests, setIncomingRequests] = useState([]);
  const [friendsLoading, setFriendsLoading] = useState(false);
  const [selectedFriend, setSelectedFriend] = useState(null);
  const [isSendingRequest, setIsSendingRequest] = useState(false);
  const [requestMessage, setRequestMessage] = useState("");
  const [pendingRequestAction, setPendingRequestAction] = useState(null);
  const [helpText, setHelpText] = useState("");
  const socketRef = useRef(null);
  const transcriptEndRef = useRef(null);
  const activeModeRef = useRef(mode);
  const selectedFriendRef = useRef(selectedFriend);

  useEffect(() => {
    activeModeRef.current = mode;
  }, [mode]);

  useEffect(() => {
    selectedFriendRef.current = selectedFriend;
  }, [selectedFriend]);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, status]);

  useEffect(() => {
    return () => {
      socketRef.current?.close(1000, "Page closed");
    };
  }, []);

  useEffect(() => {
    if (!token) {
      setFriends([]);
      setIncomingRequests([]);
      return undefined;
    }

    let active = true;
    const refresh = async () => {
      try {
        const [friendData, requestData, presenceData] = await Promise.all([
          apiRequest("/friends/", token),
          apiRequest("/friends/requests/incoming", token),
          apiRequest("/presence/online", token),
        ]);
        if (!active) return;

        const onlineIds = new Set(
          (presenceData?.online_user_ids || []).map(Number),
        );
        setFriends(
          (Array.isArray(friendData) ? friendData : []).map((friend) => ({
            ...friend,
            online: onlineIds.has(Number(friend.id)),
          })),
        );
        setIncomingRequests(Array.isArray(requestData) ? requestData : []);
      } catch (error) {
        if (active) setRequestMessage(error.message);
      }
    };

    refresh();
    const timer = window.setInterval(refresh, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [token]);

  function addMessage(kind, text, from = "", time) {
    setMessages((current) => [...current, makeMessage(kind, text, from, time)]);
  }

  async function setAuthenticatedSession(accessToken, successText) {
    const profile = await apiRequest("/auth/me", accessToken);
    setCurrentUser(profile);
    setClientName(profile.username || "");
    setToken(accessToken);
    setManualToken("");
    setPassword("");
    setLoginError("");
    setNotice(successText);
  }

  async function signIn(event) {
    event.preventDefault();
    setLoginError("");
    setNotice("");
    setIsLoggingIn(true);

    try {
      const response = await fetch(`${API_BASE_URL}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password }),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(data?.detail || "Could not sign in with those details.");
      }
      if (typeof data?.message !== "string" || !data.message) {
        throw new Error("The server did not return an access token.");
      }
      await setAuthenticatedSession(data.message, "You’re signed in and ready.");
    } catch (error) {
      setLoginError(error.message || "Could not reach the chat server.");
    } finally {
      setIsLoggingIn(false);
    }
  }

  async function signUp(event) {
    event.preventDefault();
    setLoginError("");
    setNotice("");
    setIsLoggingIn(true);

    try {
      const registration = await fetch(`${API_BASE_URL}/auth/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: signupUsername.trim(),
          email: email.trim(),
          password,
        }),
      });
      const registrationData = await registration.json().catch(() => null);
      if (!registration.ok) {
        throw new Error(
          registrationData?.detail || "Could not create your account.",
        );
      }

      const login = await fetch(`${API_BASE_URL}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password }),
      });
      const loginData = await login.json().catch(() => null);
      if (!login.ok) {
        throw new Error(
          loginData?.detail ||
            "Your account was created, but automatic sign-in failed. Please sign in.",
        );
      }
      if (typeof loginData?.message !== "string" || !loginData.message) {
        throw new Error(
          "Your account was created, but the server did not return an access token. Please sign in.",
        );
      }

      await setAuthenticatedSession(
        loginData.message,
        "Your account is ready. You’re signed in.",
      );
      setIsSignupMode(false);
    } catch (error) {
      setLoginError(error.message || "Could not create your account.");
    } finally {
      setIsLoggingIn(false);
    }
  }

  async function useAccessToken(event) {
    event.preventDefault();
    const value = manualToken.trim();
    if (!value) {
      setLoginError("Paste an access token to continue.");
      return;
    }
    setLoginError("");
    setIsLoggingIn(true);
    try {
      await setAuthenticatedSession(value, "Access token added. You’re ready.");
      setShowTokenForm(false);
    } catch (error) {
      setLoginError(error.message || "That access token could not be verified.");
    } finally {
      setIsLoggingIn(false);
    }
  }

  function clearSession() {
    socketRef.current?.close(1000, "Signed out");
    socketRef.current = null;
    setToken("");
    setCurrentUser(null);
    setManualToken("");
    setStatus("disconnected");
    setPartner(null);
    setSelectedFriend(null);
    setMessages([]);
    setNotice("You’ve signed out.");
  }

  function closeActiveSocket(reason = "Changing chat") {
    const socket = socketRef.current;
    if (socket) {
      socketRef.current = null;
      socket.close(1000, reason);
    }
    setStatus("disconnected");
    setPartner(null);
  }

  function selectMode(nextMode) {
    if (nextMode === mode) return;
    closeActiveSocket("Changing chat mode");
    setMode(nextMode);
    setMessages([]);
    setDraft("");
    setLoginError("");
    setNotice("");
    if (nextMode !== "private") setSelectedFriend(null);
  }

  function startChat() {
    if (!token) {
      setLoginError("Sign in or add an access token before connecting.");
      return;
    }
    if (socketRef.current) closeActiveSocket("Starting another chat");

    let urlPath;
    if (mode === "global") {
      const sender = clientName.trim();
      const recipient = recipientName.trim();
      if (!sender || !recipient) {
        setLoginError("Enter your chat name and the recipient’s chat name.");
        return;
      }
      urlPath = `/ws/${encodeURIComponent(sender)}`;
    } else if (mode === "room") {
      const room = roomName.trim();
      if (!room) {
        setLoginError("Enter a room name to join.");
        return;
      }
      urlPath = `/ws/room/${encodeURIComponent(room)}`;
    } else if (mode === "random") {
      urlPath = "/ws/random";
    } else if (mode === "private") {
      const friend = selectedFriendRef.current;
      if (!friend) {
        setLoginError("Choose a friend from the list before connecting.");
        return;
      }
      urlPath = "/private/ws/private";
    } else {
      return;
    }

    setMessages([]);
    setDraft("");
    setPartner(null);
    setLoginError("");
    setNotice("");
    setStatus("connecting");

    const wsProtocol = API_BASE_URL.startsWith("https:") ? "wss:" : "ws:";
    const apiAddress = API_BASE_URL.replace(/^https?:/, wsProtocol);
    const socket = new WebSocket(
      `${apiAddress}${urlPath}?token=${encodeURIComponent(token)}`,
    );
    socketRef.current = socket;

    socket.onopen = () => {
      if (socketRef.current !== socket) return;
      if (activeModeRef.current === "random") {
        setStatus("waiting");
      } else {
        setStatus("connected");
        if (activeModeRef.current === "private") {
          addMessage("system", `Private chat connected with ${selectedFriendRef.current?.username || "your friend"}.`);
          loadPrivateHistory(socket, selectedFriendRef.current);
        } else if (activeModeRef.current === "room") {
          addMessage("system", `Connected to the “${roomName.trim()}” room.`);
        } else {
          addMessage("system", `Connected as ${clientName.trim()}.`);
        }
      }
    };

    socket.onmessage = (event) => {
      if (socketRef.current !== socket) return;
      handleSocketMessage(event.data, socket);
    };

    socket.onerror = () => {
      if (socketRef.current !== socket) return;
      setStatus("error");
      setLoginError("Could not connect. Check that the chat server is running.");
    };

    socket.onclose = (event) => {
      if (socketRef.current !== socket) return;
      socketRef.current = null;
      setStatus("disconnected");
      setPartner(null);
      if (event.code !== 1000 && event.code !== 1001) {
        setLoginError(
          event.code === 1008
            ? "The server closed this connection. Check your access and try again."
            : "The connection ended. You can connect again.",
        );
      }
    };
  }

  function handleSocketMessage(rawData, socket) {
    let data;
    try {
      data = JSON.parse(rawData);
    } catch {
      addMessage("system", String(rawData));
      return;
    }

    if (typeof data === "string") {
      addMessage("system", data);
      return;
    }

    if (data.type === "matched") {
      const found = {
        id: data.partner_user_id ?? null,
        username: data.partner_username || "Stranger",
      };
      setStatus("matched");
      setPartner(found);
      addMessage("system", `You’re now chatting with ${found.username}. Say hello!`);
    } else if (data.type === "waiting") {
      setStatus("waiting");
      setPartner(null);
      addMessage("system", data.message || "Looking for someone to chat with…");
    } else if (data.type === "message") {
      const sender = data.from || "Stranger";
      if (!(mode === "room" && sender === currentUser?.username)) {
        addMessage(
          "incoming",
          data.content || data.message || "",
          sender,
          data.timestamp,
        );
      }
    } else if (data.type === "system") {
      addMessage("system", data.message || "Room update.", data.from, data.timestamp);
    } else if (data.type === "private_message") {
      const own = Number(data.sender_id) === Number(currentUser?.id);
      addMessage(
        own ? "outgoing" : "incoming",
        data.content || "",
        own ? "You" : selectedFriendRef.current?.username || "Friend",
        parseTime(data.created_at),
      );
      if (!own && Number.isInteger(Number(data.id))) {
        socket.send(JSON.stringify({ type: "delivery_ack", message_id: Number(data.id) }));
      }
    } else if (data.type === "message_saved") {
      if (data.message) {
        addMessage(
          "outgoing",
          data.message.content || "",
          "You",
          parseTime(data.message.created_at),
        );
      }
      if (!data.delivered) {
        addMessage("system", "Message saved. Your friend is currently offline.");
      }
    } else if (data.type === "message_read") {
      addMessage("system", `${selectedFriendRef.current?.username || "Your friend"} read a message.`);
    } else if (data.type === "friend_request_received") {
      addMessage("system", `Friend request received from ${data.sender_username || "someone"}.`);
      refreshFriends();
    } else if (data.type === "error") {
      addMessage("system warning", data.message || "Something went wrong.");
    } else if (
      data.type !== "delivery_ack_processed" &&
      data.type !== "read_ack_processed" &&
      data.type !== "message_sent"
    ) {
      if (data.message) addMessage("system", data.message);
      else addMessage("system", JSON.stringify(data));
    }
  }

  async function loadPrivateHistory(socket, friend) {
    if (!token || !friend) return;
    try {
      const history = await apiRequest(`/private/messages/${friend.id}`, token);
      if (socketRef.current !== socket || selectedFriendRef.current?.id !== friend.id) return;

      const historyMessages = (Array.isArray(history) ? history : []).map((item) => {
        const own = Number(item.sender_id) === Number(currentUser?.id);
        return makeMessage(
          own ? "outgoing" : "incoming",
          item.content || "",
          own ? "You" : friend.username,
          parseTime(item.created_at),
        );
      });
      setMessages((current) => {
        const connectionMessages = current.filter((entry) => entry.kind.startsWith("system"));
        return [...connectionMessages, ...historyMessages];
      });

      for (const item of history) {
        if (
          Number(item.sender_id) === Number(friend.id) &&
          ["sent", "delivered"].includes(String(item.status).toLowerCase())
        ) {
          socket.send(JSON.stringify({ type: "read_ack", message_id: Number(item.id) }));
        }
      }
    } catch (error) {
      addMessage("system warning", `Could not load history: ${error.message}`);
    }
  }

  function sendMessage(event) {
    event?.preventDefault();
    const content = draft.trim();
    const socket = socketRef.current;
    if (!content || !socket || socket.readyState !== WebSocket.OPEN) return;

    if (mode === "random" && status !== "matched") return;
    if (mode === "private" && !selectedFriend) return;
    if (mode === "global" && !recipientName.trim()) {
      setLoginError("Enter the recipient’s chat name.");
      return;
    }

    let payload;
    if (mode === "global") {
      payload = { type: "message", to: recipientName.trim(), content };
    } else if (mode === "room") {
      payload = { type: "message", message: content };
    } else if (mode === "private") {
      payload = { receiver_id: selectedFriend.id, content };
    } else {
      payload = { type: "message", content };
    }

    socket.send(JSON.stringify(payload));
    if (mode !== "private") {
      addMessage("outgoing", content, "You");
    }
    setDraft("");
  }

  function nextStranger() {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    socket.send(JSON.stringify({ type: "next", content: "" }));
    setStatus("waiting");
    setPartner(null);
    addMessage("system", "Finding someone new…");
  }

  function disconnect() {
    closeActiveSocket("User left chat");
    addMessage("system", "You left the conversation.");
  }

  async function refreshFriends() {
    if (!token) return;
    try {
      const [friendData, requestData, presenceData] = await Promise.all([
        apiRequest("/friends/", token),
        apiRequest("/friends/requests/incoming", token),
        apiRequest("/presence/online", token),
      ]);
      const onlineIds = new Set((presenceData?.online_user_ids || []).map(Number));
      setFriends(
        (Array.isArray(friendData) ? friendData : []).map((friend) => ({
          ...friend,
          online: onlineIds.has(Number(friend.id)),
        })),
      );
      setIncomingRequests(Array.isArray(requestData) ? requestData : []);
      setRequestMessage("");
    } catch (error) {
      setRequestMessage(error.message);
    }
  }

  async function sendFriendRequest(event) {
    event.preventDefault();
    const friendId = Number(friendIdInput);
    if (!Number.isInteger(friendId) || friendId <= 0) {
      setRequestMessage("Enter a valid user ID.");
      return;
    }
    setIsSendingRequest(true);
    setRequestMessage("");
    try {
      await apiRequest(`/friends/requests/${friendId}`, token, { method: "POST" });
      setRequestMessage("Friend request sent.");
      setFriendIdInput("");
    } catch (error) {
      setRequestMessage(error.message);
    } finally {
      setIsSendingRequest(false);
    }
  }

  async function respondToRequest(requestId, action) {
    setPendingRequestAction(`${requestId}:${action}`);
    try {
      await apiRequest(`/friends/requests/${requestId}/${action}`, token, {
        method: "PUT",
      });
      await refreshFriends();
    } catch (error) {
      setRequestMessage(error.message);
    } finally {
      setPendingRequestAction(null);
    }
  }

  function openPrivateChat(friend) {
    closeActiveSocket("Opening private chat");
    setSelectedFriend(friend);
    selectedFriendRef.current = friend;
    setMode("private");
    setMessages([]);
    setDraft("");
    setLoginError("");
  }

  function sendRandomFriendRequest() {
    if (!partner?.id) return;
    setIsSendingRequest(true);
    setRequestMessage("");
    apiRequest(`/friends/requests/${partner.id}`, token, { method: "POST" })
      .then(() => setRequestMessage(`Friend request sent to ${partner.username}.`))
      .catch((error) => setRequestMessage(error.message))
      .finally(() => setIsSendingRequest(false));
  }

  const isConnected = ["waiting", "connected", "matched"].includes(status);
  const details = MODE_DETAILS[mode];
  const statusClass =
    status === "matched" || status === "connected"
      ? "is-matched"
      : status === "waiting" || status === "connecting"
        ? "is-searching"
        : status === "error"
          ? "is-error"
          : "";

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#" aria-label="Elsewhere home">
          <span className="brand-mark"><Compass size={21} strokeWidth={2.2} /></span>
          <span>elsewhere</span><span className="brand-period">.</span>
        </a>
        <div className="topbar-right">
          <span className="topbar-caption"><span className="live-dot" />A little more human, one hello at a time</span>
          <button className="help-button" onClick={() => setHelpOpen((open) => !open)} aria-expanded={helpOpen} aria-label="About this chat">
            <CircleHelp size={18} />
          </button>
        </div>
      </header>

      {helpOpen && (
        <aside className="help-popover">
          <button className="popover-close" onClick={() => setHelpOpen(false)} aria-label="Close information"><X size={16} /></button>
          <strong>Every kind of conversation.</strong>
          <p>Message directly, find a room, meet someone new, or catch up privately with a friend.</p>
        </aside>
      )}

      <main className="page-content">
        <section className="intro">
          <div className="eyebrow"><Sparkles size={14} />YOUR PLACE TO CONNECT</div>
          <h1>{details.introTitle}</h1>
          <p>{details.introText}</p>
        </section>

        <nav className="mode-nav" aria-label="Chat modes">
          {MODES.map(({ id, label, icon: Icon }) => (
            <button key={id} className={`mode-tab ${mode === id ? "active" : ""}`} onClick={() => selectMode(id)} aria-current={mode === id ? "page" : undefined}>
              <Icon size={16} /><span>{label}</span>
              {id === "friends" && incomingRequests.length > 0 && <span className="request-count">{incomingRequests.length}</span>}
            </button>
          ))}
        </nav>

        <section className="workspace" aria-label={`${details.title} workspace`}>
          <div className="chat-card">
            <div className="chat-card-header">
              <div className="chat-title-group">
                <div className="chat-title-icon"><MessageCircle size={19} /></div>
                <div><h2>{details.title}</h2><span className="chat-subtitle">{details.subtitle}</span></div>
              </div>
              {mode !== "friends" && (
                <div className={`connection-pill ${statusClass}`}><span className="connection-dot" />{STATUS_COPY[status]}</div>
              )}
            </div>

            {mode === "friends" ? (
              <div className="friends-view">
                <div className="friends-view-heading">
                  <div><h3>Your friends</h3><p>Choose someone to open a private conversation.</p></div>
                  <button className="small-refresh-button" onClick={refreshFriends} disabled={!token}><RefreshCw size={14} />Refresh</button>
                </div>
                {!token ? (
                  <div className="friends-empty"><Users size={27} /><strong>Sign in to see your friends</strong><span>Your friend list and requests will show up here.</span></div>
                ) : friends.length === 0 ? (
                  <div className="friends-empty"><Users size={27} /><strong>No friends yet</strong><span>Send a request from the panel to start building your circle.</span></div>
                ) : (
                  <div className="friend-grid">
                    {friends.map((friend) => (
                      <button className="friend-card" key={friend.id} onClick={() => openPrivateChat(friend)}>
                        <span className="friend-avatar">{(friend.username || "?").slice(0, 1).toUpperCase()}<i className={friend.online ? "online" : ""} /></span>
                        <span className="friend-card-copy"><strong>{friend.username}</strong><small>{friend.online ? "Online now" : "Offline"}</small></span>
                        <MessageCircle size={16} />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <>
                <div className="conversation">
                  {messages.length === 0 ? (
                    <div className="empty-state">
                      <div className="orbit-art" aria-hidden="true">
                        <span className="orbit orbit-one" /><span className="orbit orbit-two" />
                        <span className="orbit-core">{status === "connecting" || status === "waiting" ? <RefreshCw className="spin" size={27} /> : <MessageCircle size={27} />}</span>
                        <span className="orbit-star star-one">✦</span><span className="orbit-star star-two">✳</span><span className="orbit-star star-three">·</span>
                      </div>
                      <h3>{status === "connecting" ? "Opening your chat…" : status === "waiting" ? "Looking for your person" : mode === "private" && !selectedFriend ? "Choose a friend to begin" : details.emptyTitle}</h3>
                      <p>{status === "matched" ? `You’re chatting with ${partner?.username || "someone new"}.` : details.emptyText}</p>
                      {status === "waiting" && <div className="searching-label"><span className="searching-wave" />Searching for a stranger</div>}
                    </div>
                  ) : messages.map((message) => message.kind.startsWith("system") ? (
                    <div className={`system-message ${message.kind.includes("warning") ? "system-warning" : ""}`} key={message.id}>
                      <span className="system-line" /><span>{message.text}</span><span className="system-line" />
                    </div>
                  ) : (
                    <div className={`message-row ${message.kind === "outgoing" ? "message-row-outgoing" : ""}`} key={message.id}>
                      {message.kind === "incoming" && <div className="message-avatar stranger-avatar">{(message.from || "S").slice(0, 1).toUpperCase()}</div>}
                      <div className={`message-bubble message-${message.kind}`}>
                        {message.kind === "incoming" && <span className="message-sender">{message.from}</span>}
                        <p>{message.text}</p><time>{message.time}</time>
                      </div>
                      {message.kind === "outgoing" && <div className="message-avatar you-avatar">Y</div>}
                    </div>
                  ))}
                  <div ref={transcriptEndRef} />
                </div>

                <form className="composer" onSubmit={sendMessage}>
                  <label className="sr-only" htmlFor="message">Write a message</label>
                  <textarea id="message" placeholder={status === "matched" || status === "connected" ? "Write something nice…" : "Connect to start messaging"} value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) sendMessage(event);
                  }} disabled={!isConnected || mode === "random" && status !== "matched" || mode === "private" && !selectedFriend} rows={1} maxLength={5000} />
                  <button className="send-button" type="submit" aria-label="Send message" disabled={!draft.trim() || !isConnected || mode === "random" && status !== "matched" || mode === "private" && !selectedFriend}><ArrowUp size={19} /></button>
                </form>
                <div className="composer-footnote">
                  <span><LockKeyhole size={12} />{mode === "private" ? "Private conversation" : "Your conversation is live"}</span>
                  <span>Enter to send · Shift + Enter for a new line</span>
                </div>
              </>
            )}
          </div>

          <aside className="side-column">
            <section className="session-card">
              <div className="side-heading">
                <div className="side-heading-icon"><Users size={17} /></div>
                <div><h2>Your session</h2><p>{currentUser ? `Signed in as ${currentUser.username}` : "Sign in to connect"}</p></div>
              </div>

              {!token ? (
                <>
                  <div className="auth-section">
                    <div className="auth-intro"><LockKeyhole size={15} /><span>{isSignupMode ? "Create an account to start chatting" : "Sign in to unlock your chats"}</span></div>
                    <form className="auth-form" onSubmit={isSignupMode ? signUp : signIn}>
                      {isSignupMode && (
                        <>
                          <label htmlFor="signup-username">Username</label>
                          <input id="signup-username" autoComplete="username" placeholder="Choose a chat name" value={signupUsername} onChange={(event) => setSignupUsername(event.target.value)} required />
                        </>
                      )}
                      <label htmlFor="email">Email address</label>
                      <input id="email" type="email" autoComplete="email" placeholder="you@example.com" value={email} onChange={(event) => setEmail(event.target.value)} required />
                      <label htmlFor="password">Password</label>
                      <input id="password" type="password" autoComplete={isSignupMode ? "new-password" : "current-password"} placeholder="Your password" value={password} onChange={(event) => setPassword(event.target.value)} required />
                      <button className="sign-in-button" type="submit" disabled={isLoggingIn}>{isLoggingIn ? (isSignupMode ? "Creating account…" : "Signing in…") : (isSignupMode ? "Create account" : "Sign in")}{!isLoggingIn && <ArrowUp size={16} />}</button>
                    </form>
                    <button className="auth-mode-toggle" onClick={() => { setIsSignupMode((signup) => !signup); setLoginError(""); setNotice(""); }} type="button">
                      {isSignupMode ? "Already have an account? Sign in" : "New here? Create an account"}
                    </button>
                    {!isSignupMode && <button className="token-toggle" onClick={() => { setShowTokenForm((show) => !show); setLoginError(""); }} type="button" aria-expanded={showTokenForm}>Use an access token instead<ChevronDown size={15} className={showTokenForm ? "chevron-open" : ""} /></button>}
                    {showTokenForm && (
                      <form className="token-form" onSubmit={useAccessToken}>
                        <label className="sr-only" htmlFor="access-token">Access token</label>
                        <input id="access-token" type="password" autoComplete="off" placeholder="Paste your JWT access token" value={manualToken} onChange={(event) => setManualToken(event.target.value)} />
                        <button type="submit" aria-label="Use access token" disabled={isLoggingIn}><Check size={16} /></button>
                      </form>
                    )}
                  </div>
                </>
              ) : (
                <div className="signed-in-panel">
                  <div className="signed-in-note"><span className="signed-in-dot" />Signed in securely for this session</div>
                  <button className="sign-out-button" onClick={clearSession}>Sign out</button>
                </div>
              )}

              {(loginError || notice) && <div className={`form-notice ${loginError ? "notice-error" : "notice-success"}`} role={loginError ? "alert" : "status"}>
                {loginError || notice}<button onClick={() => { setLoginError(""); setNotice(""); }} aria-label="Dismiss message"><X size={14} /></button>
              </div>}

              {mode !== "friends" && (
                <>
                  {mode === "global" && (
                    <div className="mode-settings">
                      <label htmlFor="client-name">Your chat name</label>
                      <input id="client-name" value={clientName} onChange={(event) => setClientName(event.target.value)} placeholder="Your username" disabled={isConnected} />
                      <label htmlFor="recipient-name">Send to</label>
                      <input id="recipient-name" value={recipientName} onChange={(event) => setRecipientName(event.target.value)} placeholder="Their chat name" disabled={isConnected} />
                    </div>
                  )}
                  {mode === "room" && (
                    <div className="mode-settings">
                      <label htmlFor="room-name">Room name</label>
                      <input id="room-name" value={roomName} onChange={(event) => setRoomName(event.target.value)} placeholder="e.g. general" disabled={isConnected} />
                    </div>
                  )}
                  {mode === "private" && (
                    <div className="mode-settings friend-picker">
                      <label>Choose a friend</label>
                      {!token ? <p className="picker-hint">Sign in to load your friends.</p> : friends.length === 0 ? <p className="picker-hint">No friends found yet. Add one below.</p> : friends.map((friend) => (
                        <button key={friend.id} className={`friend-picker-row ${selectedFriend?.id === friend.id ? "selected" : ""}`} onClick={() => {
                          if (selectedFriend?.id !== friend.id) {
                            closeActiveSocket("Switching friend");
                            setSelectedFriend(friend);
                            selectedFriendRef.current = friend;
                            setMessages([]);
                          }
                        }} disabled={isConnected}>
                          <span className="friend-avatar small">{friend.username.slice(0, 1).toUpperCase()}<i className={friend.online ? "online" : ""} /></span>
                          <span>{friend.username}</span><small>{friend.online ? "Online" : "Offline"}</small>
                        </button>
                      ))}
                    </div>
                  )}
                  <div className="chat-actions">
                    {mode === "random" && isConnected ? (
                      <>
                        <button className="primary-action next-action" onClick={nextStranger} disabled={status !== "matched"}><RefreshCw size={17} />Next stranger</button>
                        {status === "matched" && partner?.id && <button className="friend-request-action" onClick={sendRandomFriendRequest} disabled={isSendingRequest}><UserPlus size={15} />{isSendingRequest ? "Sending…" : "Add stranger as friend"}</button>}
                        <button className="stop-action" onClick={disconnect}><Square size={14} fill="currentColor" />Stop</button>
                      </>
                    ) : isConnected ? (
                      <button className="stop-action connected-stop" onClick={disconnect}><Square size={14} fill="currentColor" />Disconnect</button>
                    ) : (
                      <button className="primary-action" onClick={startChat} disabled={status === "connecting" || mode === "private" && !selectedFriend}>
                        {status === "connecting" ? <RefreshCw className="spin" size={17} /> : mode === "room" ? <DoorOpen size={17} /> : mode === "private" ? <LockKeyhole size={17} /> : mode === "global" ? <Send size={17} /> : <Compass size={17} />}
                        {status === "connecting" ? "Connecting…" : mode === "room" ? "Join room" : mode === "private" ? "Open private chat" : mode === "global" ? "Connect to direct chat" : "Find someone"}
                      </button>
                    )}
                  </div>
                </>
              )}

              <div className="session-footnote"><Radio size={14} /><span>{status === "matched" ? `In a conversation${partner?.username ? ` with ${partner.username}` : ""}` : status === "waiting" ? "Keeping an eye out for someone" : status === "connected" ? `Connected in ${mode === "room" ? roomName : mode === "private" ? selectedFriend?.username || "private chat" : "direct chat"}` : "You can leave or switch chats at any time"}</span></div>
            </section>

            <section className="friends-panel-card">
              <div className="friends-panel-title">
                <div><div className="side-heading-icon"><UserPlus size={16} /></div><h3>Friends</h3></div>
                <button className="icon-refresh" onClick={refreshFriends} disabled={!token} aria-label="Refresh friends"><RefreshCw size={14} /></button>
              </div>
              <form className="add-friend-form" onSubmit={sendFriendRequest}>
                <label htmlFor="friend-id">Add by user ID</label>
                <div><input id="friend-id" type="number" min="1" value={friendIdInput} onChange={(event) => setFriendIdInput(event.target.value)} placeholder="Enter user ID" disabled={!token} /><button type="submit" disabled={!token || isSendingRequest} aria-label="Send friend request"><ArrowUp size={17} /></button></div>
              </form>
              {requestMessage && <p className="request-message" role="status">{requestMessage}</p>}

              <div className="request-section">
                <div className="request-section-heading"><span>Incoming requests</span><b>{incomingRequests.length}</b></div>
                {!token ? <p className="request-empty">Sign in to manage requests.</p> : incomingRequests.length === 0 ? <p className="request-empty">You’re all caught up.</p> : incomingRequests.map((request) => (
                  <div className="request-row" key={request.request_id}>
                    <div className="request-avatar">{(request.sender_username || "?").slice(0, 1).toUpperCase()}</div>
                    <div className="request-person"><strong>{request.sender_username}</strong><span>Wants to connect</span></div>
                    <button className="accept-request" onClick={() => respondToRequest(request.request_id, "accept")} disabled={pendingRequestAction === `${request.request_id}:accept`} aria-label={`Accept ${request.sender_username}`}><Check size={15} /></button>
                    <button className="reject-request" onClick={() => respondToRequest(request.request_id, "reject")} disabled={pendingRequestAction === `${request.request_id}:reject`} aria-label={`Reject ${request.sender_username}`}><X size={15} /></button>
                  </div>
                ))}
              </div>

              <div className="friend-list-mini">
                <div className="request-section-heading"><span>Your friends</span><b>{friends.length}</b></div>
                {!token || friends.length === 0 ? <p className="request-empty">{token ? "Friends will appear here." : "Sign in to see your friends."}</p> : friends.slice(0, 4).map((friend) => (
                  <button className="friend-mini-row" key={friend.id} onClick={() => openPrivateChat(friend)}>
                    <span className="friend-avatar tiny">{friend.username.slice(0, 1).toUpperCase()}<i className={friend.online ? "online" : ""} /></span>
                    <span>{friend.username}</span><small>{friend.online ? "Online" : "Offline"}</small>
                  </button>
                ))}
                {friends.length > 4 && <button className="see-all-friends" onClick={() => selectMode("friends")}>See all {friends.length} friends</button>}
              </div>
            </section>

            <section className="how-card">
              <div className="how-title"><Sparkles size={16} /><h3>Good chats start small</h3></div>
              <div className="tip-row"><span className="tip-number">01</span><p>A simple “hey” is a pretty great opener.</p></div>
              <div className="tip-row"><span className="tip-number">02</span><p>Be curious. Everyone has a story.</p></div>
              <div className="tip-row"><span className="tip-number">03</span><p>Not your conversation? There’s always another.</p></div>
              <div className="how-stamp"><ShieldCheck size={15} /><span>Take conversations at your own pace</span></div>
            </section>

            <div className="privacy-note"><span><LockKeyhole size={14} /></span><span>Private messages are saved to your account. Other chat modes are live.</span></div>
          </aside>
        </section>

        <footer className="page-footer">
          <span>elsewhere<span className="brand-period">.</span></span>
          <span>A little curiosity goes a long way.</span>
          <span className="footer-note"><Send size={12} />Made for curious minds</span>
        </footer>
      </main>
    </div>
  );
}

export default App;

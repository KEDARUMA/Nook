// 定数: 設定画面の言語名は、それぞれの言語で表示する。
const NOOK_LANGUAGES = {
  ja: "日本語", en: "English", "zh-Hans": "简体中文", "zh-Hant": "繁體中文",
  ko: "한국어", es: "Español", "pt-BR": "Português (Brasil)", fr: "Français",
  de: "Deutsch", ru: "Русский", hi: "हिन्दी", ar: "العربية",
};
const nookLanguage = globalThis.NOOK_LOCALE ?? "ja";
const nookMessages = globalThis.NOOK_MESSAGES ?? {};
const NOOK_MESSAGE_SLOT = /\{\{(\d+)\}\}/g;
document.documentElement.lang = nookLanguage;
document.documentElement.dir = nookLanguage === "ar" ? "rtl" : "ltr";

// 関数: 日本語の文言を翻訳し、ファイル名や件数などは元の値のまま差し込む。
function nookText(message, ...values) {
  if (typeof message !== "string" && !Array.isArray(message)) return message;
  const key = typeof message === "string" ? message : message.reduce(
    (text, part, index) => index ? `${text}{{${index - 1}}}${part}` : part, "",
  );
  const translated = Object.hasOwn(nookMessages, key) ? nookMessages[key] : key;
  return values.length ? translated.replace(NOOK_MESSAGE_SLOT, (_, index) => {
    const value = String(values[index]);
    return nookLanguage === "ar" && value ? `\u2068${value}\u2069` : value;
  }) : translated;
}

// 関数: アプリが返す既知のエラーテンプレートを安全な正規表現に変える。
function nookErrorPatterns() {
  if (nookLanguage === "ja") return [];
  return Object.keys(nookMessages).filter((key) => key.includes("{{0}}")).map((key) => {
    const parts = key.split(/\{\{\d+\}\}/);
    const length = parts.join("").trim().length;
    const expression = parts.map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("([\\s\\S]*?)");
    return {key, length, regex: new RegExp(`^${expression}$`)};
  }).filter(({length}) => length >= 3).sort((a, b) => b.length - a.length);
}

// 定数: サーバーから受け取る可変メッセージの翻訳候補。
const nookErrors = nookErrorPatterns();

// 関数: APIの既知のメッセージを翻訳し、外部プログラムなどの詳細はそのまま返す。
function nookMessage(message) {
  if (nookLanguage === "ja" || typeof message !== "string" || !/[ぁ-んァ-ン一-龯]/u.test(message)) return message;
  if (Object.hasOwn(nookMessages, message)) return nookText(message);
  if (message.length > 2000) return message;
  for (const {key, regex} of nookErrors) {
    const match = regex.exec(message);
    if (match) return nookText(key, ...match.slice(1));
  }
  const divider = message.lastIndexOf("　");
  if (divider > 0) {
    const detail = message.slice(divider + 1);
    const translated = nookMessage(detail);
    if (translated !== detail) return `${message.slice(0, divider)} — ${translated}`;
  }
  return message;
}

// 関数: データを表示する前に、HTMLに書かれたラベルと読み上げ用の属性を翻訳する。
function applyNookLanguage() {
  if (nookLanguage !== "ja") {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode: (node) => node.parentElement?.closest("script, style") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
    });
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const key = node.data.trim();
      if (key && Object.hasOwn(nookMessages, key)) node.data = node.data.replace(key, () => nookText(key));
    }
    const attrs = ["aria-label", "title", "placeholder", "alt", "aria-description"];
    for (const element of document.querySelectorAll(attrs.map((attr) => `[${attr}]`).join(", "))) {
      for (const attr of attrs) {
        const value = element.getAttribute(attr);
        if (value && Object.hasOwn(nookMessages, value)) element.setAttribute(attr, nookText(value));
      }
    }
  }
  const select = document.getElementById("nook-language");
  select.replaceChildren(...Object.entries(NOOK_LANGUAGES).map(([code, name]) => new Option(name, code)));
  select.value = nookLanguage;
  select.addEventListener("change", () => {
    if (!Object.hasOwn(NOOK_LANGUAGES, select.value)) return;
    document.cookie = `nook-language=${select.value}; Path=/; Max-Age=31536000; SameSite=Lax`;
    if (document.cookie.split("; ").includes(`nook-language=${select.value}`)) location.reload();
    else select.value = nookLanguage;
  });
}

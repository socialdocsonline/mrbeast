// Keep IDs and default models aligned with backend/app/ai_providers.py.
export const AI_PROVIDERS = [
  { id: "openai", label: "OpenAI (ChatGPT)", model: "gpt-4o-mini", keyHint: "sk-...", website: "https://platform.openai.com/" },
  { id: "anthropic", label: "Anthropic (Claude)", model: "claude-haiku-5-5", keyHint: "sk-ant-...", website: "https://console.anthropic.com/" },
  { id: "gemini", label: "Google Gemini", model: "gemini-1.5-flash", keyHint: "AIza...", website: "https://aistudio.google.com/" },
  { id: "mistral", label: "Mistral AI", model: "mistral-small-latest", keyHint: "Enter API key", website: "https://console.mistral.ai/" },
  { id: "deepseek", label: "DeepSeek", model: "deepseek-chat", keyHint: "sk-...", website: "https://platform.deepseek.com/" },
  { id: "xai", label: "xAI (Grok)", model: "grok-4.7", keyHint: "Enter API key", website: "https://console.x.ai/" },
  { id: "groq", label: "Groq", model: "openai/gpt-oss-120b", keyHint: "Enter API key", website: "https://console.groq.com/" },
  { id: "fireworks", label: "Fireworks AI", model: "accounts/fireworks/models/deepseek-v4p1-flash-1017", keyHint: "Enter API key", website: "https://fireworks.ai/" },
  { id: "oathbreaker", label: "Oathbreaker AI", model: "oathbreaker-qwen4-35b-a3b", keyHint: "Enter API key", website: "https://oathbreaker.ai/" },
  { id: "nomask", label: "NoMask AI", model: "grok-4-3", keyHint: "Enter API key", website: "https://nomask.ai/" },
  { id: "openuncensored", label: "OpenUncensored", model: "deepseek-rsi", keyHint: "ou-...", website: "https://openuncensored.com/" },
  { id: "sudoroute", label: "SudoRoute", model: "deepseek-v4.1-flash-uncensored", keyHint: "sk-sudoroute-...", website: "https://sudoroute.com/" },
  { id: "venice", label: "Venice AI", model: "default", keyHint: "Enter Venice API key", website: "https://venice.ai/settings/api" },
];

export function getAiProvider(id) {
  return AI_PROVIDERS.find((provider) => provider.id === id) || AI_PROVIDERS.find((provider) => provider.id === "anthropic");
}

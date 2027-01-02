// Keep IDs and default models aligned with backend/app/ai_providers.py.
export const AI_PROVIDERS = [
  { id: "openai", label: "OpenAI (ChatGPT)", model: "gpt-4o-mini", keyHint: "sk-...", website: "https://platform.openai.com/" },
  { id: "anthropic", label: "Anthropic (Claude)", model: "claude-haiku-5-5", keyHint: "sk-ant-...", website: "https://console.anthropic.com/" },
  { id: "deepseek", label: "DeepSeek", model: "deepseek-chat", keyHint: "sk-...", website: "https://platform.deepseek.com/" },
  { id: "oathbreaker", label: "Oathbreaker AI", model: "oathbreaker-qwen4-35b-a3b", keyHint: "Enter API key", website: "https://oathbreaker.ai/" },
  { id: "openuncensored", label: "OpenUncensored", model: "deepseek-rsi", keyHint: "ou-...", website: "https://openuncensored.com/" },
  { id: "sudoroute", label: "SudoRoute", model: "deepseek-v4.1-flash-uncensored", keyHint: "sk-sudoroute-...", website: "https://sudoroute.com/" },
  { id: "venice", label: "Venice AI", model: "default", keyHint: "Enter Venice API key", website: "https://docs.venice.ai/" },
  { id: "featherless", label: "Featherless", model: "Qwen/Qwen3.8-27B", keyHint: "Enter Featherless API key", website: "https://featherless.ai/docs/overview" },
  { id: "abliteration", label: "Abliteration.ai", model: "abliterated-model-large-flash-v2", keyHint: "Enter Abliteration API key", website: "https://docs.abliteration.ai/" },
  { id: "uncensoredcom", label: "Uncensored.com", model: "deepseek-v4.1-flash-abliterated", keyHint: "Enter Uncensored.com API key", website: "https://uncensored.com/api" },
  { id: "cleus", label: "Cleus", model: "deepseek-v4.1-flash-abliterated", keyHint: "clsk_live-...", website: "https://cleus.ai/developers" },
  { id: "nanogpt", label: "NanoGPT", model: "z-ai/glm-5.3", keyHint: "Enter NanoGPT API key", website: "https://nano-gpt.com/api" },
  { id: "nomask", label: "NoMask AI", model: "deepseek-v4-1-flash-1214-abliterated", keyHint: "Enter NoMask API key", website: "https://docs.nomask.ai/" },
  { id: "chutes", label: "Chutes", model: "dealignai/DeepSeek-V4.1-Flash-1214-UNCENSORED-TEE", keyHint: "Enter Chutes API key", website: "https://chutes.ai/docs/" },
  { id: "arliai", label: "ArliAI", model: "Qwen3.8-27B-Derestricted", keyHint: "Enter ArliAI API key", website: "https://arliai.com/docs/api" },
  { id: "gab", label: "Gab AI", model: "deepseek-v4-1-flash-abliterated", keyHint: "Enter Gab API key", website: "https://gab.ai/docs/api" },
  { id: "openrouter", label: "OpenRouter", model: "thedrummer/cydonia-24b-v4.1", keyHint: "Enter OpenRouter API key", website: "https://openrouter.ai/docs/api-reference/overview" },
  { id: "naga", label: "NagaAI", model: "thedrummer/cydonia-24b-v4.1", keyHint: "Enter NagaAI API key", website: "https://docs.naga.ac" },
  // `free: true` marks a provider that works with no API key.
  { id: "horde", label: "AI Horde (free)", model: "koboldcpp/Qwen3.5-35B-A3B-heretic-v2", keyHint: "No key needed", website: "https://aihorde.net", free: true },
];

export function getAiProvider(id) {
  return AI_PROVIDERS.find((provider) => provider.id === id) || AI_PROVIDERS.find((provider) => provider.id === "anthropic");
}

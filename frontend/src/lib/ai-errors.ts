// The backend allows up to 215 seconds for transcription and preparation.
export const AI_PREPARATION_TIMEOUT_MS = 225_000;

export const transcriptionErrors = {
  transcription_failed: "No captions were available, and automatic transcription failed.",
  transcription_limit: "This video could not be transcribed within the provider's spending limit.",
  transcription_not_configured: "No captions were available, and automatic transcription is unavailable.",
  transcription_retry_later: "Automatic transcription was recently requested. Please try again later.",
  transcription_timeout: "Automatic transcription took too long. Please try again later.",
};

const messages: Record<string, string> = {
  ...transcriptionErrors,
  service_unavailable: "The AI service is temporarily busy. Please try again shortly.",
  rate_limited: "The provider's request limit was reached. Please try again later.",
  model_unavailable: "The configured AI model is unavailable. Please check the backend model setting.",
  ai_not_configured: "AI access is unavailable. Please check the backend API key and billing settings.",
  no_api_key: "Transcript access is not configured.",
  no_captions: "This video has no available captions to summarize.",
  video_unavailable: "This video's transcript is unavailable.",
  max_attempts: "This video reached its generation attempt limit.",
  timeout: "AI generation took too long. Please try again.",
  api_error: "AI generation failed. Please try again shortly.",
};

export function aiErrorMessage(reason?: string): string {
  return (reason && messages[reason]) || reason || "AI generation failed. Please try again.";
}

export async function readAiGenerationResponse(response: Response) {
  // A gateway can time out while FastAPI still owns the generation claim.
  if (response.status === 502 || response.status === 504) return { status: "pending" };
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? "Could not prepare study material. Please try again.");
  return data;
}

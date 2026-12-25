import { NextResponse } from 'next/server';

// The language model on the Raspberry Pi can take almost a minute
export const maxDuration = 60;

/**
 * Handle POST requests from the AskMartino chat.
 * The question is forwarded to the AI on the Raspberry Pi: the token stays on the server.
 * @param request The incoming request object containing the question
 * @returns A JSON response with the answer, or an error code ('question' | 'busy' | 'offline')
 */
export async function POST(request: Request) {
  // Parse and validate the question
  const body = await request.json().catch(() => null);
  const question = typeof body?.question === 'string' ? body.question.trim() : '';
  if (question.length < 2 || question.length > 300) {
    return NextResponse.json({ error: 'question' }, { status: 400 });
  }

  try {
    const { AI_URL, AI_TOKEN } = process.env;
    if (!AI_URL || !AI_TOKEN) throw new Error('AI not configured. Set AI_URL and AI_TOKEN');

    // Visitor IP: used by the Pi only to limit the questions per minute, never saved
    const ip = request.headers.get('x-forwarded-for')?.split(',')[0].trim() || 'unknown';

    const res = await fetch(`${AI_URL}/chiedi`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-api-token': AI_TOKEN, 'x-client-ip': ip },
      body: JSON.stringify({ domanda: question }),
      cache: 'no-store',
      signal: AbortSignal.timeout(57000)
    });
    if (res.status === 429) return NextResponse.json({ error: 'busy' }, { status: 429 });
    if (!res.ok) throw new Error(`AI answered ${res.status}`);

    const { risposta, audio, fonte } = await res.json();
    return NextResponse.json({ answer: risposta, audio: audio ?? null, generated: fonte === 'modello' });
  } catch (err: unknown) {
    // Log the details server-side, the chat shows a generic message to the visitor
    console.error('Ask error:', err);
    return NextResponse.json({ error: 'offline' }, { status: 503 });
  }
}

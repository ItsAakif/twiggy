// Voice input for the chat composer via the browser Web Speech API
// (SpeechRecognition). Free, frontend-only, no backend or API key. Chrome and
// Edge ship it (audio is processed on Google's servers); Firefox does not, so
// the mic button simply hides there. Requires a secure context: localhost
// counts, and production hosting provides HTTPS. The recognition language
// defaults to en-IN (Indian English, which also handles Hinglish reasonably);
// pass hi-IN for Devanagari Hindi. The API is missing from TypeScript's DOM
// lib, so the minimal surface used here is declared locally.
//
// Flow: interim results stream into the composer live; when recognition ends
// naturally after a final result, onFinal fires so the composer can send the
// spoken query directly. A manual stop (mic pressed again, typing, unmount)
// or an error suppresses the auto-send and leaves the text for editing.

import { useCallback, useEffect, useRef, useState } from 'react';

interface SpeechRecognitionEventLike {
  results: {
    length: number;
    [index: number]: { isFinal: boolean; 0: { transcript: string } };
  };
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function recognitionCtor(): SpeechRecognitionCtor | null {
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

const ERROR_MESSAGES: Record<string, string> = {
  'not-allowed':
    'Microphone access was denied. Allow it in the browser bar and try again.',
  'service-not-allowed':
    'Voice input is blocked here. Allow microphone access and try again.',
  'audio-capture': 'No microphone was found. Plug one in and try again.',
  'no-speech': 'No speech was heard. Try again.',
  network: 'The speech service could not be reached. Check your connection.',
};

export interface SpeechToText {
  supported: boolean;
  listening: boolean;
  error: string | null;
  toggle: () => void;
  stop: () => void;
}

interface Session {
  finalText: string;
  sawFinal: boolean;
  failed: boolean;
  manual: boolean;
}

export function useSpeechToText(
  onTranscript: (text: string) => void,
  onFinal?: (text: string) => void,
  lang = 'en-IN',
): SpeechToText {
  const [supported] = useState(() => recognitionCtor() !== null);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const sessionRef = useRef<Session>({
    finalText: '',
    sawFinal: false,
    failed: false,
    manual: false,
  });
  const onTranscriptRef = useRef(onTranscript);
  onTranscriptRef.current = onTranscript;
  const onFinalRef = useRef(onFinal);
  onFinalRef.current = onFinal;

  const stop = useCallback(() => {
    sessionRef.current.manual = true;
    recognitionRef.current?.stop();
  }, []);

  const toggle = useCallback(() => {
    if (listening) {
      sessionRef.current.manual = true;
      recognitionRef.current?.stop();
      return;
    }
    const Ctor = recognitionCtor();
    if (!Ctor) {
      return;
    }
    setError(null);
    sessionRef.current = { finalText: '', sawFinal: false, failed: false, manual: false };
    const recognition = recognitionRef.current ?? new Ctor();
    recognitionRef.current = recognition;
    recognition.lang = lang;
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.onresult = (event) => {
      let text = '';
      for (let i = 0; i < event.results.length; i += 1) {
        const result = event.results[i];
        text += result[0].transcript;
        if (result.isFinal) {
          sessionRef.current.finalText += result[0].transcript;
          sessionRef.current.sawFinal = true;
        }
      }
      onTranscriptRef.current(text);
    };
    recognition.onerror = (event) => {
      sessionRef.current.failed = true;
      setError(ERROR_MESSAGES[event.error] ?? 'Voice input failed. Try again.');
      setListening(false);
    };
    recognition.onend = () => {
      setListening(false);
      const session = sessionRef.current;
      const spoken = session.finalText.trim();
      if (session.sawFinal && !session.failed && !session.manual && spoken) {
        onFinalRef.current?.(spoken);
      }
    };
    try {
      recognition.start();
      setListening(true);
    } catch {
      setError('Voice input could not start. Try again.');
    }
  }, [listening, lang]);

  useEffect(() => {
    return () => {
      sessionRef.current.manual = true;
      recognitionRef.current?.abort();
      recognitionRef.current = null;
    };
  }, []);

  return { supported, listening, error, toggle, stop };
}

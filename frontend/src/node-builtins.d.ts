// Minimal ambient declarations for the Node builtins read by the brand tests.
// The project ships without @types/node on purpose (no new dependencies), so
// this file covers only what src/components/brand/brand.test.tsx uses. If
// @types/node is ever added, delete this shim to avoid duplicate declarations.

declare module 'node:fs' {
  interface BinaryFile {
    readonly length: number;
    readonly [index: number]: number;
    readUInt16LE(offset: number): number;
    readUInt32BE(offset: number): number;
    slice(start: number, end?: number): { toString(encoding?: string): string };
  }
  export function readFileSync(path: string): BinaryFile;
  export function readFileSync(path: string, encoding: 'utf8'): string;
}

declare module 'node:url' {
  export function fileURLToPath(url: URL): string;
}

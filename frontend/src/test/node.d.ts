// O front não depende de @types/node; os testes só precisam ler um arquivo do disco.
declare module 'node:fs' {
  export function readFileSync(path: string, encoding: 'utf8'): string
  export function readdirSync(path: string): string[]
}
declare const process: { cwd(): string }

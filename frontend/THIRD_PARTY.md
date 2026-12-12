# Material de terceiros no front

## Ícones

Os ícones de `src/components/Icon.tsx` são desenhos próprios do GoldFish (licença do projeto), em traço
simples (grade de 24 px, traço de 2, pontas e junções arredondadas). Formas triviais, como as setas
(chevrons) e os retângulos do painel, coincidem com as de conjuntos livres como Lucide e Feather, porque
não há outro jeito de desenhar uma seta. Nenhum arquivo ou pacote desses conjuntos foi copiado ou
instalado: o Lucide não estava disponível (sem rede e sem cópia local).

Se os ícones forem trocados pelos do Lucide (licença ISC, github.com/lucide-icons/lucide), o aviso
exato do `LICENSE` do pacote instalado precisa ser acrescentado a este arquivo no mesmo commit.

## Selos de classe e ícones de menu (Chessigma): LICENÇA NÃO VERIFICADA

Origem: arquivos do site Chessigma, trazidos pelo dono do projeto para a pasta `icons/` da raiz (fora do git:
`icons/chessigma-icons` e `icons/chessigma-menu-icons`). A licença e as condições de uso e redistribuição
desses arquivos NÃO foram verificadas. **Pendência bloqueante antes de publicar o repositório**: confirmar a
licença com o dono ou com o site, ou trocar os arquivos por desenhos próprios ou de licença livre.

Em `src/assets/icons/` ficam só os usados, reduzidos (sem alterar o desenho):

- `seal-<classe>-48.webp` e `seal-<classe>-96.webp`: selos de classe (melhor, excelente, bom, imprecisão, erro,
  capivarada, oportunidade perdida, brilhante) e o selo de livro, nas escalas 1x e 2x. Não há selo de "ótimo":
  essa classe mantém o símbolo desenhado pelo app. O selo de forçado (`chessigma-forced`) não é usado: o dado não existe.
- `menu-<nome>.webp` (128 px): home, games, openings, train, coach, bots e streak, usados no menu lateral.

O mapa de classe para selo está em `src/classes.ts` e `src/sealImages.ts`; o de menu, em `src/menuIcons.ts`.
Nada é carregado de endereço externo: os arquivos entram no pacote do Vite.

## Fonte Inter (empacotada localmente)

Pacote `@fontsource/inter` 5.3.1, licença SIL Open Font License 1.1. Texto do `LICENSE` do pacote:

    Copyright 2016 The Inter Project Authors (https://github.com/rsms/inter) Inter-Italic[opsz,wght].ttf: Copyright 2016 The Inter Project Authors (https://github.com/rsms/inter)
    
    This Font Software is licensed under the SIL Open Font License, Version 1.1.
    This license is copied below, and is also available with a FAQ at:
    http://scripts.sil.org/OFL
    
    
    -----------------------------------------------------------
    SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007
    -----------------------------------------------------------
    
    PREAMBLE
    The goals of the Open Font License (OFL) are to stimulate worldwide
    development of collaborative font projects, to support the font creation
    efforts of academic and linguistic communities, and to provide a free and
    open framework in which fonts may be shared and improved in partnership
    with others.
    
    The OFL allows the licensed fonts to be used, studied, modified and
    redistributed freely as long as they are not sold by themselves. The
    fonts, including any derivative works, can be bundled, embedded,
    redistributed and/or sold with any software provided that any reserved
    names are not used by derivative works. The fonts and derivatives,
    however, cannot be released under any other type of license. The
    requirement for fonts to remain under this license does not apply
    to any document created using the fonts or their derivatives.
    
    DEFINITIONS
    "Font Software" refers to the set of files released by the Copyright
    Holder(s) under this license and clearly marked as such. This may
    include source files, build scripts and documentation.
    
    "Reserved Font Name" refers to any names specified as such after the
    copyright statement(s).
    
    "Original Version" refers to the collection of Font Software components as
    distributed by the Copyright Holder(s).
    
    "Modified Version" refers to any derivative made by adding to, deleting,
    or substituting -- in part or in whole -- any of the components of the
    Original Version, by changing formats or by porting the Font Software to a
    new environment.
    
    "Author" refers to any designer, engineer, programmer, technical
    writer or other person who contributed to the Font Software.
    
    PERMISSION & CONDITIONS
    Permission is hereby granted, free of charge, to any person obtaining
    a copy of the Font Software, to use, study, copy, merge, embed, modify,
    redistribute, and sell modified and unmodified copies of the Font
    Software, subject to the following conditions:
    
    1) Neither the Font Software nor any of its individual components,
    in Original or Modified Versions, may be sold by itself.
    
    2) Original or Modified Versions of the Font Software may be bundled,
    redistributed and/or sold with any software, provided that each copy
    contains the above copyright notice and this license. These can be
    included either as stand-alone text files, human-readable headers or
    in the appropriate machine-readable metadata fields within text or
    binary files as long as those fields can be easily viewed by the user.
    
    3) No Modified Version of the Font Software may use the Reserved Font
    Name(s) unless explicit written permission is granted by the corresponding
    Copyright Holder. This restriction only applies to the primary font name as
    presented to the users.
    
    4) The name(s) of the Copyright Holder(s) or the Author(s) of the Font
    Software shall not be used to promote, endorse or advertise any
    Modified Version, except to acknowledge the contribution(s) of the
    Copyright Holder(s) and the Author(s) or with their explicit written
    permission.
    
    5) The Font Software, modified or unmodified, in part or in whole,
    must be distributed entirely under this license, and must not be
    distributed under any other license. The requirement for fonts to
    remain under this license does not apply to any document created
    using the Font Software.
    
    TERMINATION
    This license becomes null and void if any of the above conditions are
    not met.
    
    DISCLAIMER
    THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
    EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF
    MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT
    OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL THE
    COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
    INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL
    DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
    FROM, OUT OF THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM
    OTHER DEALINGS IN THE FONT SOFTWARE.

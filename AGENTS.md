## Development

When starting the dev server, use background mode:

```
astro dev --background
```

Manage the background server with `astro dev stop`, `astro dev status`, and `astro dev logs`.

## Documentation

Full documentation: https://docs.astro.build

Consult these guides before working on related tasks:

- [Adding pages, dynamic routes, or middleware](https://docs.astro.build/en/guides/routing/)
- [Working with Astro components](https://docs.astro.build/en/basics/astro-components/)
- [Using React, Vue, Svelte, or other framework components](https://docs.astro.build/en/guides/framework-components/)
- [Adding or managing content](https://docs.astro.build/en/guides/content-collections/)
- [Adding styles or using Tailwind](https://docs.astro.build/en/guides/styling/)
- [Supporting multiple languages](https://docs.astro.build/en/guides/internationalization/)


## Blog content defaults

- In blog glossary or term-definition sections, use a compact two-column Markdown table immediately after a short paragraph. The existing `.prose h2#먼저-알아둘-용어 + p + table` style gives it a bounded scroll area; preserve this structure so the internal scrollbar applies. Do not use collapsible disclosures for glossaries.

- In blog articles, keep source links in the final `참고 자료` section; avoid repeating inline citation links in the body when that section is present.

- For emphasis in blog posts, use HTML `<strong>...</strong>` instead of Markdown `**...**`; the current generated pages display the asterisks literally.
- Ensure glossary tables fit within mobile viewports; keep the `max-width: 640px` override in `src/styles/terminal.css` so terms and descriptions wrap without causing page-level horizontal overflow.

## Blog tag rules

- For every new blog post, reuse the existing tag vocabulary when it fits. Apply only tags that are relevant to that post; the list is not a checklist.
- The reusable tags currently in use are: `AI 보안`, `Ethernaut`, `LLM 보안`, `OWASP`, `OWASP Top 10`, `Prompt Injection`, `Solidity`, `Wargame`, `Web3`, `개인정보`, `네트워크 보안`, `논문리뷰`, `보안`, `보안 사고`, `블로그`, `애플리케이션 보안`, `침해사고 분석`, `컨퍼런스`, and `X스크랩`.
- Add a new tag only for a broad topic likely to categorize multiple future posts. Do not create one-off tags for a specific incident, CVE, product, organization, event title, or post number; avoid near-duplicate labels. Keep spelling and capitalization consistent with the existing vocabulary.
- For daily X security-scrap posts, use `보안` and `X스크랩`; do not add tags naming that day's incident or vulnerability.
- When a new reusable tag is warranted, add it to the vocabulary in this section and use it consistently on related future posts.

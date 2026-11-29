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

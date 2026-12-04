// @ts-check
import { defineConfig } from 'astro/config';

// https://astro.build/config
export default defineConfig({
  // поменяйте на адрес вашего сайта (нужно для RSS)
  site: 'https://likecats007.github.io',
  redirects: {
    '/blog/eip-1155-erc1155-multi-token/': '/blog/eip-1155-multi-token/',
    '/blog/eip-20-erc20-token-standard/': '/blog/eip-20-token-standard/',
    '/blog/eip-2612-erc2612-permit/': '/blog/eip-2612-permit/',
    '/blog/eip-721-erc721-nft-standard/': '/blog/eip-721-nft-standard/',
  },
  markdown: {
    // подсветка кода отключена: весь код рисуется одним «фосфорным» цветом,
    // как на настоящем терминале
    syntaxHighlight: false,
  },
});

import { marked } from "marked";

function markdownToHtml(content) {
  const renderer = new marked.Renderer();
  renderer.link = (href, title, text) =>
    `<a target="_blank" href="${href}" title="${title}">${text}</a>`;

  let html = marked.parse(content, {
    breaks: false,
    gfm: true,
    renderer: renderer,
  });
  return html;
}

export { markdownToHtml };

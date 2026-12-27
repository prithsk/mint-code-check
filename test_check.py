import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from check import compare, main


def page(*blocks):
    return "\n\nSome text.\n\n".join(f"```{lang}\n{body}\n```" for lang, body in blocks)


class Mistakes(unittest.TestCase):
    """Each of these breaks what a reader would copy, so each must be found."""

    def bad(self, en, tr):
        self.assertTrue(compare(en, tr, "es"), "missed a planted mistake")

    def test_missing_block(self):
        self.bad(page(("bash", "npm i -g mint"), ("bash", "mint dev")), page(("bash", "npm i -g mint")))

    def test_missing_line(self):
        en = page(("python", "payload = {\n    'sub': str(user.id),\n    'exp': soon,\n}"))
        self.bad(en, page(("python", "payload = {\n    'exp': soon,\n}")))

    def test_renamed_json_key(self):
        self.bad(page(("json", '{"theme": "mint"}')), page(("json", '{"tema": "mint"}')))

    def test_renamed_capitalized_key(self):
        self.bad(page(("json", '{"Effect": "Allow"}')), page(("json", '{"Efecto": "Allow"}')))

    def test_changed_config_value(self):
        self.bad(page(("json", '{"theme": "mint"}')), page(("json", '{"theme": "menta"}')))

    def test_changed_command(self):
        self.bad(page(("bash", "mint broken-links")), page(("bash", "mint enlaces-rotos")))

    def test_changed_url(self):
        en = page(("javascript", 'fetch("https://api.example.com/v1/users")'))
        self.bad(en, page(("javascript", 'fetch("https://api.ejemplo.com/v1/usuarios")')))

    def test_translated_identifier(self):
        self.bad(page(("typescript", "const user = getUser(id)")), page(("typescript", "const usuario = getUser(id)")))

    def test_extra_block_gives_one_finding(self):
        blocks = [("json", '{"group": "A", "pages": ["one"]}'), ("json", '{"tabs": [{"tab": "B"}]}'),
                  ("json", '{"anchors": [{"href": "https://x.dev"}]}')]
        extra = ("json", '{"versions": [{"version": "1.0.0", "expanded": true}]}')
        found = compare(page(*blocks), page(blocks[0], extra, blocks[1], blocks[2]), "es")
        self.assertEqual(len(found), 1, found)


class Translations(unittest.TestCase):
    """These are normal translation work, so the check must stay quiet."""

    def ok(self, en, tr):
        self.assertEqual(compare(en, tr, "es"), [])

    def test_same_code(self):
        self.ok(page(("bash", "mint dev")), page(("bash", "mint dev")))

    def test_translated_comments(self):
        self.ok(
            page(("bash", "# Install the CLI\nnpm i -g mint  # once"), ("js", "// Get the user\nconst u = 1 /* id */")),
            page(("bash", "# Instala la CLI\nnpm i -g mint  # una vez"), ("js", "// Obtiene el usuario\nconst u = 1 /* identificador */")),
        )

    def test_translated_label(self):
        self.ok(
            page(("json", '{"group": "Overview", "title": "Help"}')),
            page(("json", '{"group": "Resumen", "title": "Ayuda"}')),
        )

    def test_translated_yaml_title(self):
        self.ok(page(("yaml", "title: Get started\nmode: wide")), page(("yaml", "title: Empezar\nmode: wide")))

    def test_translated_sentence_in_string(self):
        self.ok(page(("python", 'print("Hello there, friend")')), page(("python", 'print("Hola, amigo mío")')))

    def test_locale_path(self):
        self.ok(page(("json", '{"href": "/guides/setup"}')), page(("json", '{"href": "/es/guides/setup"}')))

    def test_translated_placeholder(self):
        self.ok(
            page(("bash", "curl https://<your-domain>/api -H 'Key: YOUR_API_KEY'")),
            page(("bash", "curl https://<tu-dominio>/api -H 'Key: TU_CLAVE_API'")),
        )

    def test_placeholder_word_required(self):
        self.ok(page(("json", '{"siteId": "required", "id": "optional"}')), page(("json", '{"siteId": "obligatorio", "id": "optionnel"}')))

    def test_quoted_key_names_a_label(self):
        self.ok(page(("json", '{"tab": "SDKs", "tag": "NEW"}')), page(("json", '{"tab": "SDK", "tag": "NUEVO"}')))

    def test_translated_keywords(self):
        self.ok(page(("yaml", "keywords: ['configuration', 'setup']")), page(("yaml", "keywords: ['configuración', 'ajustes']")))

    def test_translated_jsx_text(self):
        self.ok(
            page(("jsx", 'return <>See <a href="/p">pricing</a> for details.</>')),
            page(("jsx", 'return <>Consulta <a href="/p">precios</a> para más detalles.</>')),
        )
        self.ok(page(("js", "const a = <h1>Hello, world!</h1>")), page(("js", "const a = <h1>Hola, mundo</h1>")))

    def test_apostrophe_in_jsx_text(self):
        self.ok(
            page(("jsx", 'x = <><a href="/p">pricing</a> for information.</>')),
            page(("jsx", "x = <><a href=\"/p\">tarifs</a> pour plus d'informations.</>")),
        )

    def test_chinese_sentence_in_jsx(self):
        self.ok(page(("jsx", "x = <>Contact your admin now.</>")), page(("jsx", "x = <>请联系您的管理员以启用此功能。</>")))

    def test_dropped_text_tag_on_a_prose_block(self):
        self.ok(page(("text", "Ask a question.")), page(("", "Haz una pregunta.")))

    def test_prose_blocks_are_skipped(self):
        self.ok(page(("mdx", "# Hello\nA note.")), page(("mdx", "# Hola\nUna nota.")))


class PullRequest(unittest.TestCase):
    def test_base_only_checks_changed_translations(self):
        with tempfile.TemporaryDirectory() as root:
            def git(*args):
                subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.com",
                                "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

            def write(path, body):
                os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
                with open(os.path.join(root, path), "w", encoding="utf-8") as handle:
                    handle.write(page(("bash", body)) + "\n")

            git("init", "-q")
            for name in ("one.mdx", "two.mdx"):
                write("docs/" + name, "mint dev")
            write("docs/es/one.mdx", "mint dev")
            write("docs/es/two.mdx", "mint roto")
            git("add", "-A")
            git("commit", "-qm", "start")
            git("branch", "base")
            write("docs/es/one.mdx", "mint desarrollo")
            git("commit", "-qam", "translate")
            for in_actions, place in (("", "es/one.mdx:2"), ("true", "es/one.mdx,line=2::")):
                out = io.StringIO()
                with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": in_actions}), contextlib.redirect_stdout(out):
                    code = main([os.path.join(root, "docs"), "--base", "base"])
                self.assertEqual(code, 1)
                self.assertIn(place, out.getvalue())
                self.assertNotIn("es/two.mdx", out.getvalue())


if __name__ == "__main__":
    unittest.main()

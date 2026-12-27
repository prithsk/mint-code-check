# mint-code-check

[![Demo of mint-code-check finding 15 of 924 translated pages with different code](docs/demo.webp)](https://cdn.jsdelivr.net/gh/prithsk/mint-code-check@2aed77b871/docs/demo.mp4)

[Watch the demo with sound](https://cdn.jsdelivr.net/gh/prithsk/mint-code-check@2aed77b871/docs/demo.mp4). Sascha Ende made the music and it comes from [ende.app](https://ende.app/en) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). I trimmed it for length.

A translated docs page should keep the same code as the English page. Comments, labels and sentences can change. Commands, keys, values, URLs and identifiers should not.

`mint-code-check` compares the fenced code blocks and reports the places where a translation changed more than the words. It is one Python file with no dependencies, and it runs as a GitHub Action or from a terminal.

## Results on the public Mintlify docs

I ran it on [mintlify/docs](https://github.com/mintlify/docs) at commit `9a7b6cef9` from December 23, 2026. Each translation was compared with the English page as it stood when the translation last changed, so pages that are only waiting for an update do not count.

It checked 924 translated pages and reported 80 lines on 15 of them. I read those pages against the English ones, and the lines come from these differences.

| Page | Languages | Difference from English |
| --- | --- | --- |
| `deploy/authentication-setup` | es, fr, zh | The login example has no `'sub': str(current_user.id)` line |
| `guides/help-center` | es, fr, zh | The navigation example has no `"root"` lines |
| `organize/navigation` | es, fr, zh | Some examples show different content |
| `organize/pages` | es, fr, zh | There is a dated example that English does not have |
| `create/text` | zh | The "Escape examples" block is missing |
| `optimize/seo` | zh | The value `"target": "all"` was translated |
| `cli/commands` | es | A command gained a second `--files` flag |

Some of these are small. The tool reports differences, and a person still decides which ones matter.

I also planted one mistake at a time in pages that passed. It found all 100 deleted lines, 100 renamed JSON keys, 100 changed commands and 100 removed blocks.

## Use it on pull requests

```yaml
name: Check translated code
on: pull_request

jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: prithsk/mint-code-check@main
```

[This pull request](https://github.com/prithsk/mint-code-check/pull/1) shows it running. On a pull request it only checks the translated pages that the pull request changes. Each problem shows up as an annotation on the changed file, and the job fails.

Set `docs-path` when the docs live in a folder, and `locales` when the language folders have unusual names.

## Use it from a terminal

```
python3 check.py path/to/docs
python3 check.py path/to/docs --as-translated
python3 check.py path/to/docs --base origin/main
```

## Limits

It checks shell, JSON, YAML, Python, JavaScript and a few other languages. It does not look inside Markdown, MDX, HTML or plain text blocks, and only checks that they are present.

The rules for what counts as translation are heuristics that I tuned on the Mintlify docs. Other repos may see false alarms. A wrong change inside a full sentence in a string can also slip through.

## Tests

```
python3 -m unittest test_check
```

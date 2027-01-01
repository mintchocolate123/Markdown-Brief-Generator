"""程式碼語法高亮：每種語言一條合併的正規表示式，一次掃描切成 token，顏色由風格的 CSS 決定。"""

import re
from functools import lru_cache
from html import escape
from typing import List, Tuple

C_WORDS = 'auto break case char const continue default do double else enum extern float for goto if inline int long register return short signed sizeof static struct switch typedef union unsigned void volatile while NULL'
KEYWORDS = {
    'c': C_WORDS,
    'cpp': C_WORDS + ' bool catch class constexpr delete explicit false final friend mutable namespace new noexcept nullptr operator override private protected public template this throw true try typename using virtual',
    'cs': 'abstract as async await base bool break case catch char class const continue decimal default delegate do double else enum event false finally float for foreach get if in int interface internal is lock long namespace new null object out override private protected public readonly ref return sealed set short static string struct switch this throw true try using var virtual void while yield',
    'java': 'abstract boolean break case catch char class const continue default do double else enum extends false final finally float for if implements import instanceof int interface long native new null package private protected public record return short static super switch synchronized this throw throws true try var void while',
    'kotlin': 'as break class companion continue data do else false for fun if import in interface is null object override package private protected public return sealed super suspend this throw true try val var when while',
    'js': 'as async await break case catch class const continue debugger default delete do else export extends false finally for from function get if import in instanceof let new null of return set static super switch this throw true try typeof undefined var void while yield',
    'ts': 'abstract any as async await boolean break case catch class const continue declare default delete do else enum export extends false finally for from function if implements import in instanceof interface keyof let namespace never new null number of private protected public readonly return static string super switch this throw true try type typeof undefined unknown var void while yield',
    'go': 'break case chan const continue default defer else error fallthrough false for func go goto if import int interface map nil package range return select string struct switch true type var',
    'rust': 'as async await bool break const continue crate else enum false fn for i32 i64 if impl in let loop match mod move mut pub ref return self Self static str struct super trait true type u8 u32 u64 unsafe use usize where while',
    'swift': 'as break case class continue default defer do else enum extension false for func guard if import in init inout is let nil private protocol public return self static struct switch throw throws true try var while',
    'php': 'abstract array as break case catch class const continue default do echo else elseif extends false final finally fn for foreach function if implements include interface namespace new null private protected public require return static switch this throw true try use var while',
    'py': 'and as assert async await break case class continue def del elif else except False finally for from global if import in is lambda match None nonlocal not or pass raise return self True try while with yield',
    'gd': 'and as await break class class_name const continue elif else enum export extends false for func if in is match not null onready or pass return self signal static true var void while',
    'lua': 'and break do else elseif end false for function goto if in local nil not or repeat return then true until while',
    'rb': 'and begin break case class def do else elsif end ensure false for if in module next nil not or redo rescue return self super then true unless until when while yield',
    'bash': 'case cd do done echo elif else esac exit export fi for function if in local return set source sudo then until while',
    'ps': 'begin break catch continue do else elseif end exit filter finally for foreach function if in param process return switch throw trap try until while',
    'sql': 'add all alter and as asc avg between by case check constraint count create cross database default delete desc distinct drop else end exists foreign from full group having if in index inner insert into is join key left like limit max min not null on or order outer primary references right select set sum table then union unique update values view when where with',
    'json': 'true false null',
    'yaml': 'true false null yes no on off',
    'css': '',
    'html': '',
}
ALIASES = {
    'c++': 'cpp', 'h': 'cpp', 'hpp': 'cpp', 'ino': 'cpp', 'c#': 'cs', 'csharp': 'cs', 'python': 'py', 'py3': 'py',
    'javascript': 'js', 'jsx': 'js', 'node': 'js', 'typescript': 'ts', 'tsx': 'ts', 'golang': 'go', 'rs': 'rust',
    'kt': 'kotlin', 'gdscript': 'gd', 'ruby': 'rb', 'sh': 'bash', 'shell': 'bash', 'zsh': 'bash', 'console': 'bash',
    'powershell': 'ps', 'ps1': 'ps', 'bat': 'ps', 'cmd': 'ps', 'yml': 'yaml', 'toml': 'yaml', 'ini': 'yaml',
    'xml': 'html', 'svg': 'html', 'vue': 'html', 'htm': 'html', 'scss': 'css', 'less': 'css', 'jsonc': 'json',
    'mysql': 'sql', 'sqlite': 'sql', 'txt': 'text', 'plain': 'text', '': 'text', 'blueprint': 'bp', 'ue': 'bp',
}
LABELS = {
    'c': 'C', 'cpp': 'C++', 'cs': 'C#', 'java': 'Java', 'kotlin': 'Kotlin', 'js': 'JavaScript', 'ts': 'TypeScript',
    'go': 'Go', 'rust': 'Rust', 'swift': 'Swift', 'php': 'PHP', 'py': 'Python', 'gd': 'GDScript', 'lua': 'Lua',
    'rb': 'Ruby', 'bash': 'Shell', 'ps': 'PowerShell', 'sql': 'SQL', 'json': 'JSON', 'yaml': 'YAML', 'css': 'CSS',
    'html': 'HTML', 'text': '', 'diff': 'Diff',
}

DOUBLE = r'"(?:\\.|[^"\\\n])*"'
SINGLE = r"'(?:\\.|[^'\\\n])*'"
TRIPLE = r'"""[\s\S]*?"""|' + r"'''[\s\S]*?'''"
SLASHES = r'//[^\n]*|/\*[\s\S]*?\*/'
HASH = r'#[^\n]*'
NUMBER = r'(?<![\w.])(?:0[xX][0-9A-Fa-f_]+|0[bB][01_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)[fFuUlLn]*(?![\w])'

# 語言 -> [(token 類別, 正規表示式)]，先寫的先比對；沒列的語言用預設的 // 註解
SPECIAL = {
    'py': [('com', HASH), ('str', r'(?:[rbfuRBFU]{0,2})(?:' + TRIPLE + '|' + DOUBLE + '|' + SINGLE + ')'), ('meta', r'@[\w.]+')],
    'gd': [('com', HASH), ('str', DOUBLE + '|' + SINGLE), ('meta', r'@\w+')],
    'rb': [('com', HASH), ('str', DOUBLE + '|' + SINGLE), ('var', r'[@$]\w+|:\w+')],
    'bash': [('com', r'(?<![\w$])' + HASH), ('str', DOUBLE + '|' + SINGLE), ('var', r'\$\{[^}]*\}|\$\w+|\$[@#?*]'), ('meta', r'(?<=\s)--?[A-Za-z][\w-]*')],
    'ps': [('com', HASH + r'|(?mi:^\s*rem\b[^\n]*)'), ('str', DOUBLE + '|' + SINGLE), ('var', r'\$\w+|%\w+%'), ('meta', r'(?<=\s)-[A-Za-z]\w*')],
    'lua': [('com', r'--\[\[[\s\S]*?\]\]|--[^\n]*'), ('str', DOUBLE + '|' + SINGLE)],
    'sql': [('com', r'--[^\n]*|/\*[\s\S]*?\*/'), ('str', SINGLE)],
    'json': [('var', DOUBLE + r'(?=\s*:)'), ('com', SLASHES), ('str', DOUBLE)],
    'yaml': [('com', r'(?<!\S)' + HASH), ('var', r'(?m:^[ \t-]*[\w.-]+(?=\s*[:=]))'), ('meta', r'(?m:^\s*\[[^\]\n]+\])'), ('str', DOUBLE + '|' + SINGLE)],
    'html': [('com', r'<!--[\s\S]*?-->'), ('kw', r'</?[A-Za-z][\w:-]*|/?>'), ('var', r'(?<=\s)[\w:@.-]+(?==)'), ('str', DOUBLE + '|' + SINGLE)],
    'css': [('com', SLASHES), ('str', DOUBLE + '|' + SINGLE), ('meta', r'@[\w-]+'), ('num', r'#[0-9A-Fa-f]{3,8}\b|-?\d*\.?\d+(?:[a-z]+|%)?'),
            ('var', r'--[\w-]+|[\w-]+(?=\s*:[^{\n]*[;\n])'), ('kw', r'[.#]?[A-Za-z][\w-]*(?=[^;{}]*\{)')],
    'js': [('com', SLASHES), ('str', DOUBLE + '|' + SINGLE + r'|`(?:\\.|[^`\\])*`')],
    'cs': [('com', SLASHES), ('str', r'[$@]{0,2}' + DOUBLE + '|' + SINGLE), ('meta', r'(?m:^\s*#\w+)')],
    'c': [('com', SLASHES), ('meta', r'(?m:^[ \t]*#[ \t]*\w+(?:[ \t]*<[^>\n]+>)?)'), ('str', DOUBLE + '|' + SINGLE)],
    'diff': [('add', r'(?m:^\+[^\n]*)'), ('del', r'(?m:^-[^\n]*)'), ('meta', r'(?m:^@@[^\n]*)')],
}
SPECIAL['ts'] = SPECIAL['js']
SPECIAL['cpp'] = SPECIAL['c']
DEFAULT = [('com', SLASHES), ('str', DOUBLE + '|' + SINGLE), ('meta', r'@\w+')]
PLAIN = {'text', 'diff'}


def normalize(lang: str) -> str:
    lang = lang.strip().lower()
    return ALIASES.get(lang, lang)


def label(lang: str) -> str:
    return LABELS.get(lang, lang.upper())


@lru_cache(maxsize=None)
def _pattern(lang: str):
    rules = list(SPECIAL.get(lang, DEFAULT))
    if lang not in PLAIN and lang not in ('html', 'css'):
        rules.append(('num', NUMBER))
        flags = '(?i:%s)' if lang in ('sql', 'ps') else '(?:%s)'
        words = KEYWORDS[lang].split()
        rules.append(('kw', r'\b' + flags % '|'.join(sorted(words, key=len, reverse=True)) + r'\b'))
        rules.append(('fn', r'\b[A-Za-z_]\w*(?=\s*\()'))
        if lang not in ('json', 'yaml', 'sql', 'bash', 'ps'):
            rules.append(('type', r'\b[A-Z][a-z]\w*\b'))
        rules.append(('', r'[A-Za-z_]\w*'))
    return [name for name, _ in rules], re.compile('|'.join(f'({pattern})' for _, pattern in rules))


def tokenize(code: str, lang: str) -> List[Tuple[str, str]]:
    """切成 (類別, 文字)；不認識的語言整段不上色"""
    if lang not in KEYWORDS and lang != 'diff':
        return [('', code)]
    names, pattern = _pattern(lang)
    tokens, last = [], 0
    for match in pattern.finditer(code):
        if match.end() == match.start():
            continue
        if match.start() > last:
            tokens.append(('', code[last:match.start()]))
        tokens.append((names[match.lastindex - 1], match.group()))
        last = match.end()
    tokens.append(('', code[last:]))
    return tokens


def highlight_lines(code: str, lang: str) -> List[str]:
    """回傳每一行的 HTML；跨行的字串與註解在每行各自包一層"""
    lines = ['']
    for name, text in tokenize(code, lang):
        for index, part in enumerate(text.split('\n')):
            if index:
                lines.append('')
            if part:
                lines[-1] += f'<span class="k-{name}">{escape(part, quote=False)}</span>' if name else escape(part, quote=False)
    return lines

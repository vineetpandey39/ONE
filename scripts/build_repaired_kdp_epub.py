"""Package the repaired manuscript with native EPUB navigation using Pandoc."""
import re
from pathlib import Path
import pypandoc

base = Path(r'C:\Users\pc\Documents\LAO\kdp-book-factory\output\20261130-133328-claude-code-kdp-book')
text = (base / 'book.md').read_text(encoding='utf-8')
text = re.sub(r'# Contents\n.*?(?=\\newpage)', '', text, flags=re.S)
text = text.replace('\\newpage', '')
pypandoc.convert_text(text, 'epub3', format='markdown',
    outputfile=str(base / 'format-repair' / 'KDP_Book_Professional.epub'),
    extra_args=['--toc', '--toc-depth=1', '--epub-title-page=false',
                '--resource-path=' + str(base),
                '--epub-cover-image=' + str(base / 'format-repair' / 'cover.jpg'),
                '--metadata=title:Mastering PowerShell 7 for Modern Windows Administration',
                '--metadata=author:Vineet Pandey', '--metadata=lang:en-US'])

"""Inspect the existing PowerShell listing; never create a new title."""
from openjarvis.tools.kdp_browser_publisher import open_session, close_session

context = open_session()
try:
    page = context.new_page()
    page.goto('https://kdp.amazon.com/en_US/bookshelf', wait_until='domcontentloaded')
    title = page.get_by_text('Mastering PowerShell 7 for Modern Windows Administration: Automate, Secure, and Optimize Your IT Environment', exact=True)
    card = title.evaluate("""e => {
      while(e && !e.innerText.includes('B0HCYV17N3')) e=e.parentElement;
      if(!e) throw new Error('Exact title card has no expected ASIN');
      return {text:e.innerText, links:[...e.querySelectorAll('a')].map(a=>({text:a.innerText,url:a.href}))};
    }""")
    print(card)
    content = [a['url'] for a in card['links'] if a['text'].strip() == 'Edit eBook content']
    assert len(content) == 1
    page.goto(content[0], wait_until='domcontentloaded')
    print('CONTENT PAGE:', page.url)
    print(page.locator('body').inner_text())
    print('UPLOAD INPUTS:', page.locator('input[type=file]').evaluate_all('es => es.map(e=>({id:e.id,name:e.name,accept:e.accept}))'))
finally:
    close_session(context)

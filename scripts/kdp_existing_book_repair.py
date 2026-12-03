"""Inspect the existing PowerShell listing; never create a new title."""
from openjarvis.tools.kdp_browser_publisher import open_session, close_session
from pathlib import Path
import sys
import re
from openjarvis.tools.kdp_manuscript_qc import assert_clean_manuscript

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
    print(card['text'], flush=True)
    content = [a['url'] for a in card['links'] if a['text'].strip() == 'Edit eBook content']
    if not content and 'With unpublished changes' in card['text']:
        content = ['https://kdp.amazon.com/en_US/title-setup/kindle/AGMPXLASMIDS3/content?ref_=kdp_BS_D_ta_ec']
    assert len(content) == 1
    page.goto(content[0], wait_until='domcontentloaded')
    if '--submit' in sys.argv:
        page.goto('https://kdp.amazon.com/en_US/title-setup/kindle/AGMPXLASMIDS3/pricing', wait_until='domcontentloaded')
        price = page.locator('input[name="data[digital][channels][amazon][US][price_vat_inclusive]"]')
        assert price.input_value() == '4.99'
        assert page.locator('input[name="data[digital][royalty_rate]-radio"][value="70_PERCENT"]').is_checked()
        page.get_by_role('button', name='Publish Your Kindle eBook', exact=True).click()
        page.wait_for_timeout(15000)
        evidence = Path(r'C:\Users\pc\Documents\LAO\kdp-book-factory\output\20261130-133328-claude-code-kdp-book\format-repair')
        page.screenshot(path=str(evidence / 'submission-result.png'), full_page=True)
        (evidence / 'submission-result.txt').write_text(page.locator('body').inner_text(), encoding='utf-8')
    if '--epub' in sys.argv:
        page.locator('#data-assets-interior-file-upload-AjaxInput').set_input_files(r'C:\Users\pc\Documents\LAO\kdp-book-factory\output\20261130-133328-claude-code-kdp-book\format-repair\KDP_Book_Professional.epub')
        page.wait_for_function("() => document.body.innerText.includes('KDP_Book_Professional.epub') && document.body.innerText.includes('File processing complete')", timeout=240000)
        page.get_by_role('button', name='Save as Draft', exact=True).click()
        page.wait_for_timeout(3000)
    if '--upload' in sys.argv:
        base = Path(r'C:\Users\pc\Documents\LAO\kdp-book-factory\output\20261130-133328-claude-code-kdp-book\format-repair')
        assert 'AGMPXLASMIDS3/content' in page.url
        assert_clean_manuscript(base / 'KDP_Book_Professional.docx')
        page.locator('#data-assets-interior-file-upload-AjaxInput').set_input_files(str(base / 'KDP_Book_Professional.docx'))
        page.get_by_text(re.compile(r'Manuscript .* uploaded successfully!')).first.wait_for(timeout=180000)
        page.locator('#data-assets-cover-file-upload-AjaxInput').set_input_files(str(base / 'cover.jpg'))
        page.get_by_text('Cover uploaded successfully', exact=False).first.wait_for(timeout=180000)
        page.get_by_role('button', name='Save as Draft', exact=True).click()
        page.wait_for_timeout(5000)
    if '--preview' in sys.argv:
        page.get_by_role('button', name='Launch Previewer', exact=True).click()
        page.wait_for_timeout(20000)
        print('SELECTS:', page.locator('select').evaluate_all('es=>es.map(e=>({id:e.id,options:[...e.options].map(o=>({text:o.text,value:o.value}))}))'))
        print('CONTROLS:', page.locator('button,input,[role=combobox]').evaluate_all('es=>es.map(e=>({tag:e.tagName,id:e.id,role:e.getAttribute("role"),label:e.getAttribute("aria-label"),text:e.innerText,value:e.value}))'))
        print('TOC HTML:', page.get_by_text('Table of Contents', exact=True).evaluate('e=>e.parentElement.outerHTML'))
        page.locator('#goto-option-widget-select').click()
        print('NAVIGATION:', page.locator('body').inner_text(), flush=True)
        page.keyboard.press('Escape')
        page.locator('#location-widget-input').fill('100')
        page.locator('#location-widget-input').press('Enter')
        page.wait_for_timeout(2000)
        page.screenshot(path=r'C:\Users\pc\Documents\LAO\kdp-book-factory\output\20261130-133328-claude-code-kdp-book\format-repair\kdp-preview.png')
        page.get_by_role('button', name='Back', exact=True).click()
        page.wait_for_timeout(2000)
    if '--pricing' in sys.argv:
        from openjarvis.tools.kdp_browser_publisher import _check_ai_answer
        page.get_by_text('Did you use AI tools in creating texts, images, and/or translations in your book?', exact=True).wait_for(timeout=30000)
        assert _check_ai_answer(page, True), 'AI disclosure could not be verified'
        confirmations = page.get_by_text('By clicking this, I confirm that my answers are accurate', exact=True)
        for index in range(confirmations.count()):
            label = confirmations.nth(index)
            checked = label.evaluate('e=>e.closest("[role=checkbox]")?.getAttribute("aria-checked")')
            if checked != 'true':
                label.click()
        page.get_by_role('button', name='Save and Continue', exact=True).click()
        page.wait_for_url('**/pricing*', timeout=60000)
    print('CONTENT PAGE:', page.url.split('?')[0])
    print(page.locator('body').inner_text())
    print('UPLOAD INPUTS:', page.locator('input[type=file]').evaluate_all('es => es.map(e=>({id:e.id,name:e.name,accept:e.accept}))'))
    print('FIELDS:', page.locator('input:not([type=file]),select').evaluate_all('es=>es.filter(e=>e.type!=="hidden").map(e=>({id:e.id,name:e.name,type:e.type,value:e.value,checked:e.checked}))'))
except Exception:
    print('FAILURE PAGE:', page.url, page.locator('body').inner_text(), flush=True)
    raise
finally:
    close_session(context)

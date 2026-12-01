"""Browser-assisted applications. Automated submission is opt-in per authorized recipe."""
import argparse, re, json, time
from pathlib import Path
from urllib.parse import urlsplit
import core

BLOCKED=('indeed.com','linkedin.com')
def allowed(url,p):
    try:
        o=core.origin(url); host=urlsplit(o).hostname
        return o in p['allowed_origins'] and not any(host==x or host.endswith('.'+x) for x in BLOCKED)
    except ValueError: return False

def known_values(p):
    parts=p['name'].strip().split()
    return {**{k:p.get(k,'') for k in ('name','email','phone','city','state','postal_code','country','linkedin','github','website','school','degree','major','graduation_year','resume')},'first_name':p.get('first_name') or (parts[0] if parts else ''), 'last_name':p.get('last_name') or ' '.join(parts[1:])}

def prefill(page,p):
    values=known_values(p); filled=[]
    labels={'name':r'^(full name|name|legal name)\s*\*?$','first_name':r'^(first name|given name)\s*\*?$','last_name':r'^(last name|surname|family name)\s*\*?$','email':r'^(email|email address)\s*\*?$','phone':r'^(phone|phone number|mobile phone)\s*\*?$','city':r'^city\s*\*?$','linkedin':r'^linkedin(?: profile)?(?: url)?\s*\*?$','github':r'^github(?: profile)?(?: url)?\s*\*?$','website':r'^(personal website|website|portfolio url)\s*\*?$'}
    for key,pat in labels.items():
        if not values[key]: continue
        loc=page.get_by_label(re.compile(pat,re.I))
        if loc.count()==1 and loc.is_visible() and loc.is_editable():
            try: loc.fill(values[key],timeout=1500); filled.append(key)
            except Exception: pass
    if values['resume'] and Path(values['resume']).is_file():
        loc=page.get_by_label(re.compile(r'^(resume|résumé|cv)(?: / cv)?\s*\*?$',re.I))
        if loc.count()==1 and loc.get_attribute('type')=='file':
            loc.set_input_files(values['resume']); filled.append('resume')
    return filled

def recipe_for(url,recipes):
    for r in recipes:
        if r.get('origin')==core.origin(url) and urlsplit(url).path.startswith(r.get('path_prefix','/')) and r.get('authorized') is True: return r
    return None

def auto_submit(page,p,r):
    # Only a verified one-step form and exact field selectors supplied by the user.
    if not allowed(page.url,p) or recipe_for(page.url,[r]) is None: raise ValueError('Destination not authorized')
    if page.locator('iframe[src*="captcha"], [data-sitekey], input[name*="captcha" i]').count(): raise ValueError('CAPTCHA: manual review')
    if page.locator('input[type=password]').count(): raise ValueError('Login page: manual review')
    form=page.locator(r['form_selector']); submit=form.locator(r['submit_selector'])
    if form.count()!=1 or submit.count()!=1 or not submit.is_visible(): raise ValueError('Form or submit selector not unique/visible')
    vals=known_values(p)
    covered=[]
    for key,selector in r['fields'].items():
        if key not in vals or not vals[key]: raise ValueError('Missing verified field: '+key)
        loc=form.locator(selector)
        if loc.count()!=1: raise ValueError('Field missing or ambiguous: '+key)
        typ=loc.get_attribute('type')
        if key=='resume' and typ=='file': loc.set_input_files(vals[key])
        elif typ in ('checkbox','radio','file','hidden','password'): raise ValueError('Unapproved field type: '+str(typ))
        elif loc.evaluate('(e)=>e.tagName')=='SELECT': loc.select_option(label=vals[key])
        else: loc.fill(vals[key])
        covered.append(loc.element_handle())
    controls=form.locator('input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]), select, textarea')
    for c in controls.all():
        if c.is_visible() or c.get_attribute('type')=='file':
            if not any(c.evaluate('(e, other)=>e===other',h) for h in covered): raise ValueError('Unmapped form field; manual review required')
    if not allowed(form.evaluate('(e)=>e.action'),p): raise ValueError('Form action origin not authorized')
    override=submit.get_attribute('formaction')
    if override and not allowed(submit.evaluate('(e)=>e.formAction'),p): raise ValueError('Submit action origin not authorized')
    if not form.evaluate('(e)=>e.checkValidity()'): raise ValueError('Form validation failed')
    if not allowed(page.url,p) or recipe_for(page.url,[r]) is None: raise ValueError('Unexpected redirect')
    success=page.locator(r['success_selector'])
    if success.is_visible(): raise ValueError('Confirmation already visible before submission')
    submit.click(timeout=5000)
    # Never retry after this point: a timeout may still mean the application went through.
    success.wait_for(state='visible',timeout=15000)


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--limit',type=int,default=10); ap.add_argument('--auto',action='store_true',help='Use explicitly authorized single-step recipes only'); ap.add_argument('--recipes',type=Path,default=core.ROOT/'recipes.json'); a=ap.parse_args()
    p=core.load_profile(); rows=[j for j in core.all_jobs() if j['status']=='queued'][:max(0,min(a.limit,100))]
    if not rows: print('No queued jobs. Queue some in the dashboard.'); return
    if not all(p.get(k) for k in ('name','email','resume')): raise SystemExit('Save your verified name, email and résumé first.')
    recipes=json.loads(a.recipes.read_text()) if a.auto and a.recipes.exists() else []
    for j in rows: print(f"{j['company']} — {j['title']} | {j['geo']} | {j['relocation']} | {j['apply_url']}")
    if a.auto:
        if not recipes: raise SystemExit('No authorized recipes configured. See README.')
        if input('Type APPROVE to authorize this exact batch for recipe-based submission: ')!='APPROVE': return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=False); ctx=browser.new_context(); page=ctx.new_page()
        for j in rows:
            i=j['id']; print('\n'+j['company']+' — '+j['title'])
            try:
                page.goto(j['apply_url'],wait_until='domcontentloaded',timeout=25000)
                r=recipe_for(page.url,recipes) if recipes else None
                if a.auto and r and allowed(page.url,p):
                    core.update_status([i],'needs_review','Auto attempt started; do not retry without checking employer confirmation')
                    auto_submit(page,p,r); core.update_status([i],'submitted','Configured confirmation selector observed'); print('Confirmation observed.'); time.sleep(2); continue
                if a.auto: core.update_status([i],'needs_review','No authorized matching recipe'); continue
                if allowed(page.url,p): print('Prefilled: '+', '.join(prefill(page,p)))
                else: print('Manual application only: origin not approved for automation.')
                core.update_status([i],'opened'); print('Complete remaining questions and submit in browser if appropriate.')
                cmd=input('[s] submitted and confirmed, [r] needs review, [k] skip, [q] quit: ').strip().lower()
                if cmd=='q': break
                core.update_status([i],{'s':'submitted','k':'skipped'}.get(cmd,'needs_review'),'User confirmed submission' if cmd=='s' else '')
            except Exception as e:
                core.update_status([i],'needs_review',str(e)[:500]); print('Review required:',e)
                if a.auto: print('No automatic retry. Check the employer before resubmitting.')
        browser.close()
if __name__=='__main__': main()

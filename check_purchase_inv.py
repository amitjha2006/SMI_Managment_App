import urllib.request, urllib.parse, json

params = urllib.parse.urlencode({'username': 'Test', 'password': 'Test@123'})
req = urllib.request.Request(f'http://127.0.0.1:8000/auth/login?{params}', method='POST')
r = urllib.request.urlopen(req)
body = json.loads(r.read())
token = body.get('access_token', '')

# Call /purchase-invoices endpoint (what the frontend actually uses)
req2 = urllib.request.Request(
    'http://127.0.0.1:8000/purchase-invoices?include_archived=true',
    headers={'Authorization': f'Bearer {token}'}
)
r2 = urllib.request.urlopen(req2)
print('Purchase invoices status:', r2.status)
inv_data = json.loads(r2.read())
print('Purchase invoices count:', len(inv_data))
for inv in inv_data:
    num = inv.get('invoice_number')
    arch = inv.get('is_archived')
    st = inv.get('status')
    print(f'  {num}: is_archived={arch}, status={st}')

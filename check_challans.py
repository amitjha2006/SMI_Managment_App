import urllib.request, urllib.parse, json

params = urllib.parse.urlencode({'username': 'Test', 'password': 'Test@123'})
req = urllib.request.Request(f'http://127.0.0.1:8000/auth/login?{params}', method='POST')
r = urllib.request.urlopen(req)
body = json.loads(r.read())
token = body.get('access_token', '')

# Test challans without archived (active only)
req2 = urllib.request.Request(
    'http://127.0.0.1:8000/challans?include_archived=false',
    headers={'Authorization': f'Bearer {token}'}
)
r2 = urllib.request.urlopen(req2)
data2 = json.loads(r2.read())
print('Challans (active only):', len(data2))

# Test challans with archived
req3 = urllib.request.Request(
    'http://127.0.0.1:8000/challans?include_archived=true',
    headers={'Authorization': f'Bearer {token}'}
)
r3 = urllib.request.urlopen(req3)
data3 = json.loads(r3.read())
print('Challans (with archived):', len(data3))
archived = [c for c in data3 if c.get('is_archived')]
print('Archived count:', len(archived))
for c in archived[:3]:
    num = c.get('challan_number')
    arch = c.get('is_archived')
    print(f'  {num}: is_archived={arch}')

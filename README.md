### Instructions

built on ValidaTor[https://github.com/jenfrie/tova]

- build from project root: `docker build -t tova .`
- run: `docker run -d --rm -p 1234:80 -p 1235:443 --name tova tova`
- test:
    - `curl -k https://localhost:1235/https/www.google.com/robots.txt`
    - `curl -k https://localhost:1235/https/www.cloudflare.com/robots.txt`
    - `curl -k https://localhost:1235/dohot/_acme-challenge.emaildcv.xyz/TXT`


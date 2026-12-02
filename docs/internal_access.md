# Access to the internal source (`NRRL_2014_internal`, `public: false`)

The internal bundle is built separately from the public one and is never written to `site/data/public/` or committed.
Output goes to `~/projects/NRRL/internal/site/` on the HPCC. The same static site code reads it (`?internal=1` loads
`data/internal/` if present and the viewer is allowed to see it). Nothing "hidden" is shipped in the public bundle.

Ways to view it, in order of when to build them:

1. **SSH tunnel (no setup, default).** On the HPCC: `python3 -m http.server 8080 --bind 127.0.0.1 --directory ~/projects/NRRL/internal/site`
   (inside a job or on a login node for light viewing). On the laptop: `ssh -L 8080:127.0.0.1:8080 hpcc2`, open
   `http://localhost:8080/?internal=1`. SSH is the authentication. Works from the HPCC side and from any machine with an account.
2. **Encrypted bundle (for sharing with colleagues without accounts).** A build step wraps the internal data as
   AES-256-GCM ciphertext with a key derived from a passphrase (scrypt or PBKDF2 with a high iteration count). The page asks for the
   passphrase and decrypts in a worker, so the plaintext never touches a server. The ciphertext can sit on any static host, but anyone who
   downloads it can guess the passphrase offline, so it needs a long passphrase and **putting it on a public host is the owner's call**.
3. **`.htaccess` / HTTP basic auth.** Needs a web server we control. None found on the HPCC (`~/public_html`, `~/www`,
   `/bigdata/stajichlab/www` absent; not confirmed with HPCC staff). GitHub Pages and Ceph S3 static hosting cannot do it
   (S3 only offers presigned URLs and ACLs). Revisit if a host appears.

# Security

**What it writes.** Only the folder of the research, which it makes below the current folder: `log.jsonl`, `sources/` and an empty `.lock`.

**What it reads.** This folder and the setting `GITHUB_TOKEN`. When you set it, it goes to `api.github.com` and to no other host.

**What leaves the computer.** The words of a search go to Wikipedia, OpenAlex, arXiv, GitHub, Algolia (for Hacker News) and Hugging Face, and to Crossref when OpenAlex gives no answer or has nothing. The address of a page goes to its site, and to the Internet Archive when the page is gone or the site cannot be reached. Each request names the program and this repository. There is no cookie, no account and no telemetry.

**Addresses.** Only `http` and `https`. An address of this computer or of a private network is refused, in every spelling, behind a name, and after a redirect. A public address that a router or a cloud passes on to this computer looks like any other and is not refused. The name of a host is looked up once, and the connection goes to the address that was checked. Settings for a proxy are ignored.

**The text of a page can lie to your agent.** A page can hold text that tells an agent what to do. In the output everything from a page stands behind `>` or in one line. Control characters and the letters that Unicode calls default ignorable are taken out. A part of a page counts as hidden when its HTML has `hidden`, `aria-hidden="true"`, the style `display:none`, `visibility:hidden` or `font-size:0`, or a usual class name such as `sr-only`. These parts are dropped. Text that is hidden in any other way stays, such as white letters or what a style sheet hides. An agent should treat all of it as data, and should have no more rights than the research needs.

**It does not protect you from** a source that is wrong, or from a site that shows this program another text than you see.

Please report a problem in private: <https://github.com/scubamount/scuba-research/security/advisories/new>

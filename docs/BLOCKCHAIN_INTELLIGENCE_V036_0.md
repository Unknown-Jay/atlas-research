# Atlas v0.36.0 — Blockchain Intelligence Foundations

Three read-only Transform Hub adapters:

- `bitcoin_address_snapshot`: saved Dataset node labelled `BTC 1BoatSLRHtKNngkdXEeobR76b53LETtpyT` (or a valid Bitcoin mainnet Bech32 address). Two Blockstream Esplora GETs: address stats and latest confirmed transactions. No unconfirmed/mempool transactions in the sample.
- `bitcoin_transaction_detail`: saved Dataset node labelled `BTC TX <64 hexadecimal characters>`. One Blockstream Esplora transaction JSON GET. No raw transaction retrieval or broadcast.
- `ethereum_address_snapshot`: saved Dataset node labelled `ETH 0xde0b295669a9fd93d5f28d9ec85e40f4cb697bae`. Two Etherscan API V2 GETs (native balance + 12 most recent external transactions), Ethereum mainnet (`chainid=1`). Needs `ATLAS_ETHERSCAN_API_KEY` in private `.env`.

Atlas does not add Wallet, BlockchainAddress, or Transaction graph node types in this release. The first release uses an existing Dataset input and Dataset findings, annotated with chain-specific IDs. When a dedicated graph schema is introduced, a separately audited migration will be necessary. Keep `BTC`, `BTC TX`, and `ETH` prefixes to eliminate cross-chain ambiguity. These are *public identifiers*, never a seed phrase, private key, or mnemonic.

## Security and interpretation

All network requests are fixed-host HTTPS GETs with 12-second timeouts, no retries, redirects, or environment proxy, and 480 KB response caps. No wallet connection, signing, transfer, smart contract interaction, graph writes, background polling, inferred address clusters, or sanctions/identity conclusions. Input addresses are validated against mainnet format; the Bitcoin adapter validates Base58Check or Bech32 checksum. Ethereum case-insensitive hexadecimal syntax is checked, but mixed-case EIP-55 checksums are not independently validated.

Bitcoin chain stats are address-level UTXO aggregates, not a wallet net-worth or ownership determination. Ethereum's 'native balance' excludes tokens. ETH history includes external transactions only: internal calls and ERC-20/ERC-721 transfers are outside this release. Both public explorers can lag the chain. Output includes observation time, source URL, provider, network, transaction hash/block metadata, and explicitly Unverified status. Transaction graphs must not be inferred from one input/output appearance.

Provider usage accounting, authorization, analyst review, and graph import are inherited from Transform Hub (no extra endpoint bypassing the Hub). One Transform Hub execution can make up to two upstream GETs. Existing per-provider `provider_usage.reserve` can limit `bitcoin_esplora` and `etherscan_v2` by provider name. Default public Bitcoin lookup needs no key. Etherscan key is optional and will disable Ethereum until supplied; no ACLED dependency.

## Provider docs

- Blockstream Esplora: https://github.com/Blockstream/esplora/blob/master/API.md
- Etherscan V2 transactions: https://docs.etherscan.io/api-reference/endpoint/txlist
- Etherscan V2 native balance: https://docs.etherscan.io/api-reference/endpoint/balance

## Acceptance

Review the offline tests, compile `app/blockchain_intelligence.py`, run the guarded Transform Hub installer, regenerate the frontend, run the full suite, deploy with the full Compose overlays including SpiderFoot, manually check the preview/review flow, then commit explicit files. No Alembic migration (expected `0027 (head)`).

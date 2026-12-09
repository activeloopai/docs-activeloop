---
description: "Managed cloud cost is based on consumption for compute and tiered for storage."
---

# Models & Pricing

Managed cloud cost is based on consumption for compute and tiered for storage.
{ .gb-description }

### Models

Choose the following models for querying the data.

<table><thead><tr><th>Model name</th><th width="97.26953125">Latency</th><th>Description</th></tr></thead><tbody><tr><td>activeloop-l0-retrieval</td><td>1-5s</td><td>Hybrid visual search. Just returns top_k elements.  </td></tr><tr><td>activeloop-l0</td><td>~40s</td><td>Reasoning iterations with evidence collection and verification including inline citations.</td></tr></tbody></table>

### Pricing

1M input tokens is roughly 1,000 pages of a document. Output tokens include thinking and search results.&#x20;

|               | Input             | Output            | Storage           |
| ------------- | ----------------- | ----------------- | ----------------- |
| activeloop-l0 | $1.00 / 1M tokens | $15.00 / 1M token | $99 / 100GB month |

## **Scenarios**

1. **Financial**: 2,100 pages of documents including quarterly reports, market news video transcripts, and earnings call transcripts.&#x20;
    1. Approximate total cost is **$122/month** | Input 2M tokens → $2, Output 8M tokens → $120, Free Storage
2. **Healthcare**: 8,000 pages of research documents including research papers, clinical trial documents, lab notes, and supplementary data.&#x20;
    1. Approximate total cost is **$707/month** | Input 8M tokens → $8, Output 40M tokens → $600, Storage Tier 100GB -> $99
3. **Insurance**: 120,000 pages of insurance documents including claim forms, incident reports, damage photos/videos, repair estimates, policyholder data, and investigation reports.&#x20;
    1. Approximate total cost is **$2,568/month** | Input 120M tokens → $120, Output 150M tokens → $2,250, Storage Tier 200GB → $198

## **Need Enterprise deployment?**

Activeloop is trusted by F500 including likes of [Bayer](https://www.activeloop.ai/usecase/bayer/), [Flagship Pioneering](https://www.activeloop.ai/usecase/flagshippioneering/), and [Matterport](https://www.activeloop.ai/usecase/matterport/).

* Deploy on your cloud, ensuring data never leaves your infrastructure.
* Integrate custom storage and LLMs.
* Enjoy SOC2 compliance, fine-grained access control, and SSO.

[Book a call](https://www.activeloop.ai/contact/) to discuss enterprise deployment.

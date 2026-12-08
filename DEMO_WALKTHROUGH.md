# MLens 3-5 Minute Demo

## 0:00-0:35 Purpose and architecture

- Show the MLens chat and evidence workspace.
- Explain that the sole source is the supplied 48-page textbook.
- Mention persistent MiniLM/FAISS, BM25 fusion, server-owned citations, and deterministic Python.

## 0:35-1:25 Text and table evidence

- Ask for the main learning paradigms or a confusion-matrix row.
- Open the table or citation and compare it with the rendered physical page.
- Point out that citations use physical PDF pages, not printed labels.

## 1:25-2:15 Figure evidence

- Ask for the loan-approval tree or ROC legend.
- Open Figure 7.1.1 or Figure 5.3.1.
- Verify the displayed branches or legend against the crop and source metadata.

## 2:15-3:10 Calculation

- Ask for a house-price prediction with stated area and age.
- Show the answer steps and the deterministic `Result:` line.
- Open the cited formula/source pages.
- Explain that Gemini proposes only a typed operation and operands; Python executes it.

## 3:10-4:15 Refusal and provider behavior

- Ask a clearly unsupported external question.
- Show the explicit textbook limitation and empty source list.
- Demonstrate that missing provider access is a separate service error, not a textbook abstention.

## 4:15-5:00 Verification and limits

- Summarize the 50-case held-out suite and 217 automated tests.
- State the measured local retrieval recall and the live provider limitation plainly.
- Mention the private repository and clean-clone setup if the repository is available.

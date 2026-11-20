\# TRADELOOM UCP-600

\## Product Requirements Document (PRD)



\*\*Product:\*\* TradeLoom UCP-600  

\*\*Product Category:\*\* AI-powered Trade Finance Document Auditing SaaS  

\*\*Version:\*\* 1.0  

\*\*Status:\*\* Initial Product Specification  

\*\*Primary Market:\*\* Bangladesh (RMG, Import-Export, Banking \& Freight Forwarding)  

\*\*Document Language:\*\* English  

\*\*Platform:\*\* Web Application  

\*\*Product Model:\*\* Multi-tenant B2B SaaS



\---



\# 1. Executive Summary



\## 1.1 Product Overview



TradeLoom is an AI-powered, multi-document auditing platform designed to detect, explain, and assist in resolving discrepancies in international trade documents.



The platform analyzes Letters of Credit (LCs), Commercial Invoices, Packing Lists, Bills of Lading, Certificates of Origin, Insurance Certificates, and other trade-related documents.



It extracts structured information from uploaded documents, compares relevant fields across documents, evaluates applicable LC conditions and trade finance rules, and generates an evidence-backed discrepancy report.



The platform uses:

\- AI-powered document understanding.

\- OCR and PDF text extraction.

\- Structured data extraction.

\- Deterministic comparison algorithms.

\- UCP 600 and ISBP-based rule evaluation.

\- AI-generated discrepancy explanations.

\- Human-in-the-loop verification and correction workflows.



\## 1.2 Core Value Proposition



Reduce manual document verification effort, identify potential discrepancies earlier, improve document preparation quality, and help trade professionals prepare more consistent document presentations.



\## 1.3 Product Mission



To simplify international trade documentation by making document auditing faster, more accurate, transparent, and accessible through AI-assisted automation.



\---



\# 2. Problem Statement



International trade involves multiple documents issued by different parties.



These documents contain interconnected information such as:

\- Buyer and seller information.

\- LC reference and requirements.

\- Goods descriptions.

\- Quantity and weight.

\- Shipment details.

\- Ports of loading and discharge.

\- Financial amounts.

\- Dates and deadlines.

\- Consignee and notify party information.



Even small inconsistencies can create discrepancies during document examination.



Examples:

\- Different quantities between Invoice and Packing List.

\- Incorrect or inconsistent shipment dates.

\- Incorrect port information.

\- Missing required supporting documents.

\- Differences in beneficiary or applicant information.

\- Inconsistent goods descriptions.

\- Incorrect invoice amounts or currencies.



Commercial teams often manually compare documents, which is time-consuming and susceptible to human error.



\## 2.1 Proposed Solution



TradeLoom will provide one centralized auditing environment where users can upload an LC and its associated shipping documents.



The system will:

1\. Identify document types.

2\. Extract structured information.

3\. Validate extracted information.

4\. Normalize values.

5\. Compare related document fields.

6\. Evaluate applicable LC conditions.

7\. Apply relevant UCP 600 and ISBP rules.

8\. Detect potential discrepancies.

9\. Explain findings with document-level evidence.

10\. Suggest possible corrective actions.

11\. Generate an audit report.



\## 2.2 Business Objectives



\- Reduce manual document verification time.

\- Detect inconsistencies before bank presentation.

\- Improve document preparation quality.

\- Reduce avoidable rework.

\- Provide traceable audit findings.

\- Support commercial teams with standardized verification workflows.



Note: Any market-wide discrepancy or rejection-rate statistics must be independently researched and validated before being used in marketing or business projections.



\---



\# 3. Target Market and User Personas



\## 3.1 Primary Industries



1\. Ready-Made Garments (RMG).

2\. Textile and manufacturing.

3\. Import-export businesses.

4\. Commercial banking.

5\. Buying houses.

6\. Freight forwarding.

7\. C\&F and trade documentation services.



\## 3.2 User Personas



\### Persona A: Garments Commercial Manager



Responsibilities:

\- Prepare export documentation.

\- Verify LC conditions.

\- Coordinate with buyers and banks.

\- Review shipping documents.

\- Manage discrepancy resolution.



Primary needs:

\- Fast document comparison.

\- Early discrepancy identification.

\- Clear correction instructions.

\- Audit history.



\### Persona B: Banking Trade Service Officer



Responsibilities:

\- Examine trade documents.

\- Verify document presentation against LC terms.

\- Identify discrepancies.

\- Maintain examination records.



Primary needs:

\- Evidence-backed findings.

\- Rule references.

\- Accurate document interpretation.

\- Traceable audit reports.



TradeLoom will support examination workflows but will not replace the bank's authorized document examiner or official decision-making process.



\### Persona C: Buying House Executive



Responsibilities:

\- Coordinate buyer and supplier documentation.

\- Review export documents.

\- Communicate corrections.



Primary needs:

\- Multi-document visibility.

\- Easy sharing of findings.

\- Correction tracking.

\- Multiple shipment management.



\### Persona D: C\&F / Freight Forwarding Agent



Responsibilities:

\- Coordinate shipping documents.

\- Verify shipping information.

\- Manage supporting documentation.



Primary needs:

\- Shipment data validation.

\- Missing document detection.

\- Transport document review.

\- Centralized document management.



\---



\# 4. Product Scope



\## 4.1 MVP Scope



The first release must focus on a reliable document auditing workflow.



Supported documents:



1\. Letter of Credit (LC).

2\. Commercial Invoice.

3\. Packing List.



Core capabilities:



\- User authentication.

\- Organization and audit management.

\- PDF and image upload.

\- Document classification.

\- OCR and text extraction.

\- Structured field extraction.

\- Editable extracted data.

\- Cross-document comparison.

\- Initial rule-based discrepancy detection.

\- Evidence-linked audit reports.

\- Human verification.

\- Exportable reports.



\## 4.2 Phase 2 Scope



Additional documents:



\- Bill of Lading.

\- Certificate of Origin.

\- Insurance Certificate.

\- Inspection Certificate.

\- Other supporting documents.



Additional functionality:

\- Advanced shipment validation.

\- LC condition extraction.

\- Missing document detection.

\- Expanded UCP 600 / ISBP coverage.

\- Advanced discrepancy categorization.



\## 4.3 Phase 3 Scope



\- AI correction assistant.

\- Editable correction drafts.

\- Document version management.

\- Advanced audit history.

\- Team collaboration.

\- Approval workflows.

\- Organization-specific rules.

\- Advanced analytics.



\## 4.4 Out of Scope for Initial Release



\- Automatic bank document submission.

\- Autonomous approval of trade documents.

\- Automatic alteration of original official documents.

\- Automatic issuance of replacement Bills of Lading.

\- Autonomous financial transactions.

\- Guaranteed bank acceptance.

\- Full replacement of professional trade document examiners.



\---



\# 5. Core Application Modules



The application must be divided into the following modules.



\## Module 1: Authentication and Organization Management



Features:



\- User registration.

\- Login and logout.

\- Password reset.

\- Organization creation.

\- Organization membership.

\- Role-based access control.

\- User profile.

\- Session management.



Roles:



\*\*Organization Owner\*\*

\- Manage organization.

\- Invite users.

\- Configure permissions.

\- Access organization audits.



\*\*Admin\*\*

\- Manage users and audits.

\- Configure organization settings.



\*\*Commercial Manager\*\*

\- Create and manage audits.

\- Upload documents.

\- Review findings.

\- Approve correction drafts.



\*\*Auditor\*\*

\- Review extracted data.

\- Examine findings.

\- Add comments.

\- Generate reports.



\*\*Viewer\*\*

\- Read-only access to authorized audits and reports.



Authorization must be enforced on the backend, not only in the frontend.



\## Module 2: Dashboard



The dashboard is the central workspace.



\### Required dashboard elements



1\. Total Audits.

2\. Completed Audits.

3\. Processing Audits.

4\. Audits Requiring Review.

5\. Potential Discrepancies.

6\. Recent Audit Activity.

7\. Recent Documents.

8\. Audit Status Distribution.



\### Dashboard filters



\- Date range.

\- Audit status.

\- Organization.

\- LC reference.

\- Audit owner.

\- Discrepancy status.



\### Audit statuses



\- Draft.

\- Uploading.

\- Processing.

\- Extraction Review.

\- Ready for Audit.

\- Auditing.

\- Review Required.

\- Completed.

\- Failed.



A completed audit must indicate whether findings are still awaiting human approval.



\## Module 3: Audit Management



Users can create an audit for each trade transaction or document presentation.



\### Create Audit



Required information:



\- Audit Reference.

\- LC Number.

\- Applicant.

\- Beneficiary.

\- Transaction Type.

\- Currency.

\- Audit Owner.

\- Optional Description.



Information should be pre-populated from the LC whenever possible.



\### Audit Details Page



Each audit must contain:



\- Audit overview.

\- LC information.

\- Uploaded documents.

\- Extraction status.

\- Audit progress.

\- Findings.

\- Review history.

\- Correction drafts.

\- Exported reports.



Each audit must have a unique internal ID.



Multiple audits must be independently manageable.



\---



\# 6. Document Management and Upload System



This is one of the most important modules.



\## 6.1 Supported File Formats



Initial support:

\- PDF.

\- JPG.

\- JPEG.

\- PNG.



Future support:

\- TIFF.

\- DOCX.

\- XLSX.

\- Email attachment import.



File validation must include:

\- MIME type verification.

\- File size limit.

\- Page count limit.

\- Corrupted document detection.

\- Password-protected PDF detection.

\- Malware scanning.

\- Duplicate file detection.



\## 6.2 Document Upload Workflow



Step 1: User opens an audit.



Step 2: User selects Upload Documents.



Step 3: User uploads one or multiple files.



Step 4: System validates files.



Step 5: System creates document records.



Step 6: Background processing starts.



Step 7: AI identifies document types.



Step 8: User confirms or corrects document classifications.



Step 9: Extraction begins.



Step 10: Extracted fields become available for review.



\## 6.3 Document Classification



The system must classify documents into:



\- Letter of Credit.

\- Commercial Invoice.

\- Packing List.

\- Bill of Lading.

\- Certificate of Origin.

\- Insurance Certificate.

\- Inspection Certificate.

\- Other.



Classification output must contain:



\- Predicted document type.

\- Confidence score.

\- Document ID.

\- Page count.

\- Classification status.



Low-confidence classifications must require user confirmation.



\## 6.4 Document Versioning



If a user uploads a replacement document:



\- Preserve the original file.

\- Create a new document version.

\- Record the uploader and timestamp.

\- Maintain the relationship between versions.

\- Mark old audit results as potentially stale.

\- Require reprocessing when relevant document content changes.



Never silently replace original documents.



\---



\# 7. AI Document Extraction Engine



\## 7.1 Objective



Convert unstructured documents into validated structured data.



\## 7.2 Processing Pipeline



1\. File ingestion.

2\. PDF parsing.

3\. Text extraction.

4\. OCR fallback.

5\. Layout analysis.

6\. Document classification.

7\. Field extraction.

8\. Structured output validation.

9\. Confidence evaluation.

10\. Evidence mapping.

11\. Database persistence.



\## 7.3 Extraction Strategy



Use a hybrid approach.



\*\*Text-based PDF:\*\*

\- Extract text using PyMuPDF.

\- Preserve page boundaries.

\- Capture relevant text positions.



\*\*Scanned PDF:\*\*

\- Render pages into images.

\- Apply OCR.

\- Preserve page and text coordinates.



\*\*Complex documents:\*\*

\- Use a vision-capable AI model when required.

\- Validate model output using predefined schemas.



Do not send every document to an expensive vision model when text extraction is sufficient.



\## 7.4 LC Extraction Fields



The system should extract, where present:



\### LC Identification

\- LC Number.

\- Issuing Bank.

\- Advising Bank.

\- Issuing Date.

\- Applicable Rules.

\- Documentary Credit Type.



\### Parties

\- Applicant.

\- Beneficiary.

\- Applicant Address.

\- Beneficiary Address.

\- Advising Bank.

\- Confirming Bank, if applicable.



\### Financial Information

\- LC Currency.

\- LC Amount.

\- Tolerance.

\- Available With / By.

\- Payment Terms.

\- Draft Requirements.



\### Shipment Information

\- Port of Loading.

\- Port of Discharge.

\- Latest Shipment Date.

\- Partial Shipment.

\- Transshipment.

\- Shipment Terms.

\- Place of Taking in Charge, where applicable.



\### Presentation Information

\- Expiry Date.

\- Place of Expiry.

\- Presentation Period.

\- Required Documents.

\- Required Document Conditions.



\### Goods Information

\- Goods Description.

\- Quantity.

\- Unit.

\- Unit Price.

\- Delivery Terms.



The extraction schema must be extensible because LC formats differ.



\## 7.5 Commercial Invoice Extraction Fields



\- Invoice Number.

\- Invoice Date.

\- Exporter / Seller.

\- Buyer.

\- Applicant.

\- Beneficiary.

\- Goods Description.

\- Quantity.

\- Unit.

\- Unit Price.

\- Currency.

\- Total Amount.

\- Incoterms, if stated.

\- Country of Origin.

\- Purchase Order Reference.

\- LC Reference.



\## 7.6 Packing List Extraction Fields



\- Packing List Number.

\- Packing List Date.

\- Exporter.

\- Buyer.

\- Goods Description.

\- Total Quantity.

\- Carton Count.

\- Package Details.

\- Gross Weight.

\- Net Weight.

\- Measurement / Volume.

\- Marks and Numbers.

\- LC Reference.



\## 7.7 Bill of Lading Extraction Fields



Phase 2:



\- B/L Number.

\- Shipper.

\- Consignee.

\- Notify Party.

\- Vessel Name.

\- Voyage Number.

\- Port of Loading.

\- Port of Discharge.

\- Place of Receipt.

\- Place of Delivery.

\- On-board Date.

\- Shipment Date.

\- Freight Terms.

\- Number of Originals.

\- Signature Information.

\- Document Type.

\- Relevant Clauses.



\## 7.8 Extraction Output Requirements



Every extracted field must contain:



\- Field name.

\- Raw value.

\- Normalized value.

\- Confidence score.

\- Source document ID.

\- Page number.

\- Evidence text.

\- Bounding box, when available.

\- Verification status.



Example:



{

&#x20; "field": "invoice\_number",

&#x20; "raw\_value": "INV-104",

&#x20; "normalized\_value": "INV-104",

&#x20; "confidence": 0.99,

&#x20; "source": {

&#x20;   "document\_id": "doc-001",

&#x20;   "page": 1,

&#x20;   "evidence\_text": "Invoice No: INV-104"

&#x20; },

&#x20; "verification\_status": "pending"

}



The output must pass schema validation before being stored.



AI-generated confidence scores must be treated as estimates, not calibrated probabilities, until validated against a test dataset.



\---



\# 8. Data Normalization Engine



Different documents may express the same information differently.



Examples:



\- 10,000 PCS.

\- 10000 Pieces.

\- 10,000 units.



The system should normalize these into a consistent internal representation.



\## 8.1 Normalization Categories



\### Dates

Convert valid dates to a canonical date representation while preserving the original text and handling ambiguous date formats.



\### Currency

Normalize currency codes to ISO 4217 where identifiable.



\### Amounts

Store numeric amounts using exact decimal representation.



\### Quantities

Separate numeric value and unit.



\### Names

Normalize whitespace and case for comparison without destroying original spelling.



\### Addresses

Normalize formatting while preserving complete original address information.



\### Ports

Use controlled reference data where possible, while retaining the source text.



\### Goods Descriptions

Use text normalization and semantic comparison, but do not assume different descriptions are equivalent without evaluation.



\## 8.2 Important Requirement



Never overwrite raw extracted values with normalized values.



Both must be preserved.



\---



\# 9. Cross-Document Comparison Engine



\## 9.1 Objective



Identify inconsistencies between related fields across multiple trade documents.



\## 9.2 Comparison Categories



\### Category A: Party Information

\- Applicant.

\- Beneficiary.

\- Buyer.

\- Seller.

\- Shipper.

\- Consignee.

\- Notify Party.



\### Category B: Financial Information

\- Currency.

\- Invoice Amount.

\- LC Amount.

\- Unit Price.

\- Total Value.

\- Tolerance.



\### Category C: Goods Information

\- Goods Description.

\- Quantity.

\- Unit.

\- Package Count.

\- Gross Weight.

\- Net Weight.



\### Category D: Shipment Information

\- Port of Loading.

\- Port of Discharge.

\- Vessel Name.

\- Shipment Date.

\- Delivery Information.



\### Category E: Date Information

\- LC Issuance Date.

\- Latest Shipment Date.

\- Invoice Date.

\- B/L Shipment Date.

\- Expiry Date.

\- Presentation Date.



\### Category F: Reference Information

\- LC Number.

\- Invoice Number.

\- Purchase Order.

\- B/L Number.

\- Shipment Reference.



\## 9.3 Comparison Logic



The system must not apply universal equality checks.



Each comparison must define:



\- Source documents.

\- Relevant fields.

\- Comparison type.

\- Applicable LC conditions.

\- Permitted variations.

\- Required context.

\- Result interpretation.



Comparison types:



1\. Exact match.

2\. Normalized match.

3\. Numeric comparison.

4\. Date comparison.

5\. Conditional comparison.

6\. Semantic comparison.

7\. Missing-value check.

8\. Cross-field logical validation.



\## 9.4 Comparison Output



Each comparison should generate:



\- Compared fields.

\- Source values.

\- Normalized values.

\- Difference.

\- Rule or comparison identifier.

\- Result.

\- Evidence references.



Possible results:



\- Pass.

\- Potential Discrepancy.

\- Review Required.

\- Not Applicable.

\- Insufficient Evidence.



\---



\# 10. UCP 600 and ISBP Compliance Rule Engine



\## 10.1 Objective



Evaluate relevant document conditions using a versioned and auditable rule engine.



The rule engine must be independent of the LLM.



\## 10.2 Rule Sources



\- UCP 600.

\- Applicable ISBP edition.

\- LC-specific terms and conditions.

\- Relevant supplementary rules where applicable.

\- Organization-specific internal policies.



The system must store source edition, article or paragraph references, and rule provenance.



Use properly licensed or otherwise legally permitted reference material.



\## 10.3 Rule Categories



1\. Presentation of Documents.

2\. Commercial Invoice.

3\. Transport Documents.

4\. Insurance Documents.

5\. Certificates.

6\. Shipment Requirements.

7\. Dates and Deadlines.

8\. Amount and Currency.

9\. Goods Description.

10\. Signatures and Authentication.

11\. Required Documents.

12\. LC-specific Conditions.



\## 10.4 Rule Structure



Each rule must contain:



\- Rule ID.

\- Rule Name.

\- Rule Category.

\- Source.

\- Article / Paragraph Reference.

\- Source Edition.

\- Rule Description.

\- Required Inputs.

\- Evaluation Logic.

\- Applicability Conditions.

\- Expected Output.

\- Severity.

\- Explanation Template.

\- Test Cases.

\- Version.

\- Active Status.



\## 10.5 Rule Execution



The execution sequence:



1\. Identify applicable LC terms.

2\. Identify relevant documents.

3\. Validate required inputs.

4\. Check rule applicability.

5\. Execute deterministic logic where possible.

6\. Request semantic interpretation where required.

7\. Generate findings.

8\. Attach supporting evidence.

9\. Return evaluation status.



A rule must not return Pass when necessary information is unavailable.



\## 10.6 Rule Evaluation Results



\- Pass.

\- Potential Discrepancy.

\- Review Required.

\- Not Applicable.

\- Insufficient Evidence.



The system must distinguish between an objective mismatch and a legally relevant documentary discrepancy.



\## 10.7 Important Compliance Requirement



TradeLoom must not claim complete UCP 600 or ISBP compliance until the implemented rules have been reviewed and validated by qualified trade finance professionals.



The system must display the applicable ruleset edition for every audit.



\---



\# 11. Discrepancy Detection and Classification



\## 11.1 Finding Structure



Every finding must include:



\- Finding ID.

\- Audit ID.

\- Finding Category.

\- Title.

\- Description.

\- Severity.

\- Status.

\- Related Documents.

\- Related Fields.

\- Expected Value.

\- Actual Value.

\- Difference.

\- Rule Reference.

\- Evidence.

\- Suggested Action.

\- Reviewer Notes.



\## 11.2 Severity Levels



\### Critical

Potentially serious issue requiring immediate human attention.



\### High

Material inconsistency that may affect document compliance.



\### Medium

Potential discrepancy requiring examination.



\### Low

Minor inconsistency or information requiring clarification.



\### Informational

Non-blocking observation.



Severity must be assigned using documented logic, not arbitrary LLM judgment.



\## 11.3 Finding Status



\- Open.

\- Under Review.

\- Confirmed.

\- False Positive.

\- Resolved.

\- Waiver / Accepted by Authorized Reviewer.

\- Closed.



A finding being marked Resolved does not automatically mean the underlying official document has been corrected or accepted by a bank.



\---



\# 12. AI Explanation Assistant



\## 12.1 Objective



Explain audit findings in clear business language.



The LLM must use:

\- Extracted document data.

\- Verified comparison results.

\- Applicable rule definitions.

\- Evidence references.

\- User-confirmed information.



\## 12.2 Expected Output



For each finding, generate:



1\. What happened?

2\. Which documents are affected?

3\. Which fields are inconsistent?

4\. What is the supporting evidence?

5\. Why does it matter?

6\. Which rule or LC condition is relevant?

7\. What should the user verify?

8\. What corrective action may be appropriate?



\## 12.3 AI Guardrails



\- Never invent a rule reference.

\- Never invent document values.

\- Never hide missing evidence.

\- Never treat low-confidence extraction as verified data.

\- Never make final bank acceptance decisions.

\- Never modify original documents.

\- Never generate corrections based on unsupported assumptions.



The LLM must not have unrestricted authority over the compliance engine.



\---



\# 13. Correction Assistant



\## 13.1 Objective



Assist users in resolving identified discrepancies.



\## 13.2 Workflow



1\. User opens a finding.

2\. System displays the original evidence.

3\. AI explains the potential problem.

4\. AI suggests a corrective action.

5\. User verifies the underlying information.

6\. User creates an editable correction draft.

7\. Authorized reviewer approves the draft.

8\. System exports a draft or correction instruction.

9\. System preserves the original document and full change history.



\## 13.3 Correction Types



\- Text correction suggestion.

\- Numeric correction suggestion.

\- Date correction suggestion.

\- Missing information request.

\- Document reissuance recommendation.

\- Clarification request.

\- Manual review recommendation.



\## 13.4 Restrictions



TradeLoom must never silently alter:

\- Original invoices.

\- Original Bills of Lading.

\- Certificates.

\- Official bank-issued LC documents.



Some documents require reissuance or amendment by their authorized issuer.



TradeLoom may prepare correction drafts but cannot impersonate an issuer or create unauthorized official documents.



\---



\# 14. Audit Report Generation



\## 14.1 Report Types



\- Executive Summary.

\- Full Discrepancy Report.

\- Document Comparison Report.

\- Rule Evaluation Report.

\- Review History Report.



\## 14.2 Report Contents



Header:

\- TradeLoom branding.

\- Audit Reference.

\- LC Number.

\- Organization.

\- Audit Date.

\- Report Version.



Summary:

\- Documents Reviewed.

\- Documents Missing.

\- Successful Checks.

\- Potential Discrepancies.

\- Items Requiring Review.



Detailed Findings:

\- Finding ID.

\- Severity.

\- Description.

\- Related Documents.

\- Field Values.

\- Rule References.

\- Evidence.

\- Suggested Action.

\- Reviewer Status.



Footer:

\- Generated Timestamp.

\- Ruleset Version.

\- AI Processing Disclosure.

\- Human Review Status.

\- Disclaimer.



\## 14.3 Export Formats



MVP:

\- PDF.

\- JSON.



Future:

\- XLSX.

\- DOCX.

\- Shareable internal report links.



Reports must retain a reference to the audit snapshot from which they were generated.



\---



\# 15. User Interface and Navigation Requirements



\## 15.1 Main Navigation



1\. Dashboard.

2\. Audits.

3\. Documents.

4\. Reports.

5\. Team.

6\. Settings.



\## 15.2 Required Screens



\### Screen 1: Login / Registration

\- Authentication.

\- Password recovery.

\- Organization selection.



\### Screen 2: Dashboard

\- Audit statistics.

\- Recent activity.

\- Quick actions.

\- Status overview.



\### Screen 3: Audit List

\- Search.

\- Filters.

\- Sorting.

\- Pagination.

\- Audit status.



\### Screen 4: Create Audit

\- Audit information.

\- LC reference.

\- Document upload.



\### Screen 5: Document Upload

\- Drag-and-drop.

\- Multi-file upload.

\- Upload progress.

\- File validation.

\- Document classification.



\### Screen 6: Document Review

\- PDF viewer.

\- Extracted fields.

\- Confidence indicators.

\- Source highlighting.

\- Editable fields.

\- Verification controls.



\### Screen 7: Audit Workspace

\- Document overview.

\- Processing progress.

\- Comparison status.

\- Findings summary.



\### Screen 8: Discrepancy Report

\- Findings list.

\- Severity filters.

\- Evidence viewer.

\- Rule references.

\- Review actions.



\### Screen 9: Correction Workspace

\- Original value.

\- Proposed value.

\- Explanation.

\- Reviewer approval.

\- Version history.



\### Screen 10: Report Viewer

\- Audit summary.

\- Detailed findings.

\- Export functionality.



\### Screen 11: Organization Settings

\- User management.

\- Roles.

\- Security.

\- Retention policies.

\- Organization preferences.



\## 15.3 UI/UX Principles



The interface must be:



\- Professional and enterprise-oriented.

\- Minimal and clean.

\- Information-dense without being cluttered.

\- Responsive.

\- Accessible.

\- Fast and lightweight.



Design direction:



\- Neutral background.

\- Clear typography.

\- Restrained use of color.

\- Consistent status indicators.

\- Clear document navigation.

\- Side-by-side PDF and extracted data review.

\- Strong visual hierarchy.

\- No unnecessary animations or decorative AI effects.



Important information must be understandable without relying on color alone.



\---



\# 16. System Architecture



\## 16.1 Recommended Architecture



Frontend:

\- React.

\- Next.js.

\- TypeScript.

\- Tailwind CSS.

\- PDF.js-based document viewer.



Backend:

\- Python.

\- FastAPI.

\- Pydantic.

\- SQLAlchemy.



Database:

\- PostgreSQL.

\- JSONB for flexible extraction metadata.



Storage:

\- S3-compatible private object storage.



Background Processing:

\- Celery.

\- Redis.



Document Processing:

\- PyMuPDF.

\- PaddleOCR or Tesseract.

\- Image preprocessing.



AI:

\- Vision-capable LLM.

\- Structured extraction.

\- Semantic comparison assistance.

\- Explanation generation.



Infrastructure:

\- Docker.

\- Environment-based configuration.

\- CI/CD.

\- Centralized logging and monitoring.



\## 16.2 High-Level Processing Architecture



Upload Service

→ File Validation

→ Private Object Storage

→ Processing Queue

→ PDF Parser / OCR

→ Document Classifier

→ AI Extraction

→ Schema Validation

→ Human Review

→ Database



Then:



Verified Data

→ Normalization

→ Comparison Engine

→ Compliance Rule Engine

→ Finding Generation

→ AI Explanation

→ Human Review

→ Report Generation



\## 16.3 Processing Requirements



Document processing must run asynchronously.



The frontend should receive processing updates through polling or Server-Sent Events.



The system must support:

\- Retry on temporary processing failure.

\- Idempotent processing.

\- Duplicate job prevention.

\- Processing status tracking.

\- Error reporting.

\- Per-document processing logs.



\---



\# 17. Database Requirements



Recommended entities:



1\. users

2\. organizations

3\. organization\_members

4\. audits

5\. letters\_of\_credit

6\. documents

7\. document\_versions

8\. extracted\_fields

9\. extraction\_runs

10\. comparison\_results

11\. rules

12\. ruleset\_versions

13\. rule\_evaluations

14\. findings

15\. finding\_evidence

16\. correction\_drafts

17\. audit\_events

18\. generated\_reports



\## 17.1 Core Relationships



\- One organization has multiple users.

\- One organization has multiple audits.

\- One audit has one primary LC record.

\- One audit has multiple documents.

\- One document has multiple versions.

\- One document has multiple extracted fields.

\- One audit has multiple comparison results.

\- One audit has multiple findings.

\- One finding may reference multiple evidence records.

\- One finding may have multiple correction drafts.

\- One audit has multiple generated reports.



\## 17.2 Data Integrity



\- UUID primary keys.

\- Foreign key constraints.

\- Database transactions.

\- Unique audit references per organization.

\- Indexed search fields.

\- Created and updated timestamps.

\- Soft deletion where appropriate.

\- Tenant isolation.

\- Immutable audit event history.



\---



\# 18. API Requirements



All endpoints must be versioned under `/api/v1`.



\## Authentication



POST `/api/v1/auth/register`



POST `/api/v1/auth/login`



POST `/api/v1/auth/logout`



POST `/api/v1/auth/refresh`



POST `/api/v1/auth/forgot-password`



\## Audits



POST `/api/v1/audits`



GET `/api/v1/audits`



GET `/api/v1/audits/{audit\_id}`



PATCH `/api/v1/audits/{audit\_id}`



DELETE `/api/v1/audits/{audit\_id}`



\## Documents



POST `/api/v1/audits/{audit\_id}/documents`



GET `/api/v1/audits/{audit\_id}/documents`



GET `/api/v1/documents/{document\_id}`



GET `/api/v1/documents/{document\_id}/download`



POST `/api/v1/documents/{document\_id}/reprocess`



PATCH `/api/v1/documents/{document\_id}/classification`



\## Extraction



GET `/api/v1/documents/{document\_id}/extraction`



PATCH `/api/v1/documents/{document\_id}/extraction/fields`



POST `/api/v1/documents/{document\_id}/verify`



\## Audit Processing



POST `/api/v1/audits/{audit\_id}/run`



GET `/api/v1/audits/{audit\_id}/status`



GET `/api/v1/audits/{audit\_id}/results`



\## Findings



GET `/api/v1/audits/{audit\_id}/findings`



GET `/api/v1/findings/{finding\_id}`



PATCH `/api/v1/findings/{finding\_id}/status`



POST `/api/v1/findings/{finding\_id}/comments`



\## Corrections



POST `/api/v1/findings/{finding\_id}/corrections`



GET `/api/v1/findings/{finding\_id}/corrections`



POST `/api/v1/corrections/{correction\_id}/approve`



\## Reports



POST `/api/v1/audits/{audit\_id}/reports`



GET `/api/v1/audits/{audit\_id}/reports`



GET `/api/v1/reports/{report\_id}/download`



All endpoints must enforce authentication, organization-level authorization, input validation, and appropriate audit logging.



\---



\# 19. Non-Functional Requirements



\## 19.1 Performance



Initial targets:



\- Dashboard initial load: under 3 seconds under normal test conditions.

\- Text-based PDF extraction: target under 15 seconds for a typical document.

\- Audit processing: target under 60 seconds for a defined small-document benchmark dataset.

\- Scanned documents: processing time may be longer.

\- Large audits: asynchronous processing with visible progress.



The 60-second objective must be benchmarked with actual representative files. It is not a guaranteed processing time.



\## 19.2 Scalability



The architecture must support:

\- Multiple organizations.

\- Concurrent audits.

\- Background processing workers.

\- Horizontal scaling.

\- Independent storage and processing services.



\## 19.3 Reliability



\- Processing retries.

\- Database backups.

\- Error recovery.

\- Job monitoring.

\- Idempotent operations.

\- No silent processing failures.



\## 19.4 Availability



Initial target: 99.5% monthly application availability, excluding announced maintenance and external service outages.



\## 19.5 Security



\- HTTPS.

\- Encryption at rest.

\- Private object storage.

\- Role-based access control.

\- Tenant-level data isolation.

\- Secure authentication.

\- Rate limiting.

\- Upload validation.

\- Malware scanning.

\- Secrets management.

\- Audit logging.



Uploaded documents must be treated as untrusted input.



The system must defend against malicious PDFs, embedded scripts, prompt injection inside documents, and unauthorized cross-tenant access.



AI providers must be evaluated for document retention, training usage, data residency, and confidentiality requirements.



\## 19.6 Privacy



\- No public document URLs.

\- Time-limited signed download links.

\- Configurable retention.

\- Secure deletion workflows.

\- Access logs.

\- Explicit organization-level data ownership.



\---



\# 20. AI Quality and Evaluation



The system must be evaluated using a manually verified dataset.



\## 20.1 Dataset



Initial testing target:



\- 20 LC documents.

\- 20 Commercial Invoices.

\- 20 Packing Lists.

\- Additional documents in later phases.



The dataset should include:

\- Text-based PDFs.

\- Scanned documents.

\- Different layouts.

\- Different languages where relevant.

\- Low-quality scans.

\- Documents with known discrepancies.

\- Documents without discrepancies.



Use synthetic and properly authorized anonymized documents.



\## 20.2 Evaluation Metrics



\### Extraction

\- Field-level precision.

\- Field-level recall.

\- Exact match accuracy.

\- Numeric extraction accuracy.

\- Date extraction accuracy.



\### Discrepancy Detection

\- Precision.

\- Recall.

\- F1 score.

\- False positive rate.

\- False negative rate.



\### Operational

\- Average processing time.

\- Cost per audit.

\- Manual review time.

\- Processing failure rate.



\## 20.3 Initial Quality Targets



Proposed MVP targets, to be validated on a held-out test dataset:



\- At least 95% accuracy on selected high-priority text-based fields.

\- At least 90% precision for deterministic comparison checks.

\- At least 90% recall on predefined discrepancy test cases.

\- 100% evidence references for reported document-based findings.

\- No automatic final compliance approval.



These are engineering targets, not claims of achieved product performance.



\---



\# 21. Acceptance Criteria



The MVP is considered functionally complete when the following conditions are met.



\### Authentication

\- Users can register and log in.

\- Organization membership is enforced.

\- Unauthorized access is rejected.



\### Audit Creation

\- User can create an audit.

\- Every audit has a unique reference.

\- User can access only authorized audits.



\### Document Upload

\- Multiple PDFs can be uploaded.

\- Invalid files are rejected.

\- Original files are preserved.

\- Upload status is visible.



\### Document Extraction

\- LC, Invoice, and Packing List are classified.

\- Required supported fields are extracted.

\- Extraction output passes schema validation.

\- Source page references are retained.

\- User can correct extracted fields.



\### Comparison

\- Quantity comparisons work.

\- Amount comparisons work.

\- Currency comparisons work.

\- Relevant party information is compared.

\- Missing values are identified.

\- Conditional checks do not apply blindly.



\### Discrepancy Reporting

\- Findings have clear explanations.

\- Each finding has supporting evidence.

\- User can review findings.

\- False positives can be marked.

\- Findings can be resolved or closed.



\### Reports

\- User can generate a PDF report.

\- Report contains audit information.

\- Report identifies unresolved findings.

\- Report displays ruleset version.

\- Report clearly states its human review status.



\### Security

\- Organization data is isolated.

\- Original documents remain protected.

\- All sensitive operations are authorized.

\- Important user actions are logged.



\---



\# 22. Development Roadmap



\## Phase 1: Foundation (Week 1)



\- Project initialization.

\- Frontend setup.

\- FastAPI setup.

\- Database setup.

\- Authentication.

\- Organization management.

\- Audit creation.

\- Private file storage.



Deliverable: Functional audit workspace.



\## Phase 2: Document Processing (Week 2)



\- Multi-file upload.

\- PDF parsing.

\- OCR integration.

\- Document classification.

\- LC extraction.

\- Invoice extraction.

\- Packing List extraction.

\- Pydantic validation.



Deliverable: Structured document data.



\## Phase 3: Review and Comparison (Week 3)



\- Extracted data review UI.

\- Field normalization.

\- Cross-document mapping.

\- Comparison engine.

\- Basic discrepancy detection.

\- Evidence mapping.



Deliverable: Functional document comparison.



\## Phase 4: Reporting and Rule Checks (Week 4)



\- Initial rule definitions.

\- Selected LC-specific checks.

\- Finding management.

\- AI explanation.

\- Audit report generation.

\- PDF export.



Deliverable: End-to-end MVP.



\## Phase 5: Validation and Hardening



\- Expert review.

\- Test dataset evaluation.

\- Security testing.

\- False-positive reduction.

\- Performance benchmarking.

\- Error handling.

\- Deployment.



Deliverable: Pilot-ready prototype.



\## Phase 6: Advanced Product Development



\- Bill of Lading support.

\- Certificate of Origin support.

\- Advanced UCP 600 / ISBP rules.

\- Correction assistant.

\- Team workflows.

\- Analytics.

\- Integrations.



\---



\# 23. Success Metrics



Product success must be measured using real operational results.



Primary KPIs:



1\. Average audit processing time.

2\. Reduction in manual review time.

3\. Extraction accuracy.

4\. Discrepancy detection precision.

5\. Discrepancy detection recall.

6\. False positive rate.

7\. User correction rate.

8\. Audits completed successfully.

9\. User adoption.

10\. Repeat usage.



Business KPIs:



\- Number of active organizations.

\- Monthly active commercial users.

\- Audits per organization.

\- Conversion from trial to paid.

\- Customer retention.

\- Cost per completed audit.



The product must not use the number of detected findings as a standalone success metric. More findings do not necessarily mean better auditing.



\---



\# 24. Risks and Mitigation



\## Risk 1: Incorrect OCR



Mitigation:

\- Confidence-based review.

\- Original evidence highlighting.

\- Human verification.



\## Risk 2: Incorrect Legal Interpretation



Mitigation:

\- Deterministic rules where applicable.

\- Expert-reviewed rule definitions.

\- Versioned rulesets.

\- Human decision-making.



\## Risk 3: False Positives



Mitigation:

\- Conditional comparison.

\- Rule applicability checks.

\- Precision evaluation.

\- Reviewer feedback.



\## Risk 4: AI Hallucinations



Mitigation:

\- Evidence-grounded generation.

\- Restricted rule references.

\- Schema validation.

\- No autonomous compliance decisions.



\## Risk 5: Sensitive Business Data



Mitigation:

\- Private storage.

\- Encryption.

\- Access control.

\- Retention policies.

\- Secure AI integrations.



\## Risk 6: Different Document Layouts



Mitigation:

\- Flexible extraction schemas.

\- Document-specific extraction strategies.

\- Multiple OCR approaches.

\- Representative training and evaluation datasets.



\---



\# 25. Future Opportunities



After validating the MVP, TradeLoom can expand into:



1\. Email-based document ingestion.

2\. Automated document collection.

3\. Buyer-specific documentation requirements.

4\. Bank-specific examination workflows.

5\. Trade document collaboration.

6\. Shipment tracking integration.

7\. ERP integration.

8\. Accounting software integration.

9\. API access for enterprise customers.

10\. Advanced trade finance analytics.

11\. Historical discrepancy analysis.

12\. Multi-language document processing.



These are future opportunities, not MVP commitments.



\---



\# 26. Final Product Definition



TradeLoom is an AI-assisted international trade documentation auditing platform.



Its core workflow is:



\*\*Upload → Extract → Validate → Normalize → Compare → Evaluate Rules → Detect Findings → Explain → Review → Correct → Report\*\*



The most important product principles are:



1\. Evidence before explanation.

2\. Structured data before AI reasoning.

3\. Deterministic checks before probabilistic interpretation.

4\. Human approval before official correction.

5\. Original document preservation.

6\. Transparent rule references.

7\. Secure handling of confidential trade data.



\## Final MVP Definition



A user should be able to create an audit, upload one Letter of Credit, one Commercial Invoice, and one Packing List, extract and verify their data, run automated comparisons, receive evidence-backed potential discrepancy findings, review AI explanations, and export a structured audit report.



If TradeLoom can reliably complete this workflow on real, authorized trade document samples, it will have a credible foundation for expanding into a comprehensive UCP 600 and ISBP document auditing platform.



\*\*End of PRD — Version 1.0\*\*


"""Regulatory Knowledge Corpus for Trade Finance RAG.
Contains structured statutory texts of ICC UCP 600 and ISBP 821.
"""

UCP600_CORPUS = [
    {
        "regulation": "UCP 600",
        "article": "Article 1",
        "title": "Application of UCP",
        "category": "General",
        "text": "The Uniform Customs and Practice for Documentary Credits, 2007 Revision, ICC Publication no. 600 ('UCP') are rules that apply to any documentary credit ('credit') when the text of the credit expressly indicates that it is subject to these rules. They are binding on all parties unless expressly modified or excluded by the credit."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 2",
        "title": "Definitions",
        "category": "General",
        "text": "Advising bank means the bank that advises the credit at the request of the issuing bank. Applicant means the party on whose request the credit is issued. Beneficiary means the party in whose favour a credit is issued. Complying presentation means a presentation that is in accordance with the terms and conditions of the credit, the applicable provisions of these rules and international standard banking practice."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 4",
        "title": "Credits v. Contracts",
        "category": "General",
        "text": "A credit by its nature is a separate transaction from the sale or other contract on which it may be based. Banks are in no way concerned with or bound by such contract, even if any reference whatsoever to it is included in the credit. Consequently, the undertaking of a bank to honour, to negotiate or to fulfil any other obligation under the credit is not subject to claims or defences by the applicant resulting from its relationships with the issuing bank or the beneficiary."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 5",
        "title": "Documents v. Goods, Services or Performance",
        "category": "General",
        "text": "Banks deal with documents and not with goods, services or performance to which the documents may relate."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 6",
        "title": "Availability, Expiry Date and Place for Presentation",
        "category": "Dates",
        "text": "A credit must state an expiry date for presentation. An expiry date stated for honour or negotiation will be deemed to be an expiry date for presentation. The place of the bank with which the credit is available is the place for presentation. Except as provided in sub-article 29(a), a presentation by or on behalf of the beneficiary must be made on or before the expiry date."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 14",
        "title": "Standard for Examination of Documents",
        "category": "Examination",
        "text": "a. A nominated bank acting on its nomination, a confirming bank, if any, and the issuing bank must examine a presentation to determine, on the basis of the documents alone, whether or not the documents appear on their face to constitute a complying presentation.\nb. A nominated bank acting on its nomination, a confirming bank, if any, and the issuing bank shall each have a maximum of five banking days following the day of presentation to determine if a presentation is complying.\nc. A presentation including one or more original transport documents must be made by or on behalf of the beneficiary not later than 21 calendar days after the date of shipment, but in any event not later than the expiry date of the credit.\nd. Data in a document, when read in context with the credit, the document itself and international standard banking practice, need not be identical to, but must not conflict with, data in that document, any other stipulated document or the credit.\ne. In documents other than the commercial invoice, the description of the goods, services or performance, if stated, may be in general terms not conflicting with their description in the credit.\nf. If a credit requires presentation of a document other than a transport document, insurance document or commercial invoice, without stipulating by whom the document is to be issued or its data content, banks will accept the document as presented if its content appears to fulfil the function of the required document."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 16",
        "title": "Discrepant Documents, Waiver and Notice",
        "category": "Discrepancies",
        "text": "a. When a nominated bank acting on its nomination, a confirming bank, if any, or the issuing bank determines that a presentation does not comply, it may refuse to honour or negotiate.\nb. When an issuing bank determines that a presentation does not comply, it may in its sole judgement approach the applicant for a waiver of the discrepancies.\nc. When a nominated bank, a confirming bank or the issuing bank decides to refuse to honour or negotiate, it must give a single notice to that effect to the presenter.\nd. The notice must state: i. that the bank is refusing to honour or negotiate; ii. each discrepancy in respect of which the bank refuses; and iii. the disposition of the documents.\ne. The notice must be given by telecommunication or other expeditious means no later than the close of the fifth banking day following the day of presentation."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 18",
        "title": "Commercial Invoice",
        "category": "Invoices",
        "text": "a. A commercial invoice: i. must appear to have been issued by the beneficiary (except as provided in article 38); ii. must be made out in the name of the applicant (except as provided in sub-article 38(g)); iii. must be made out in the same currency as the credit; and iv. need not be signed.\nb. A nominated bank acting on its nomination, a confirming bank, if any, or the issuing bank may accept a commercial invoice issued for an amount in excess of the amount permitted by the credit, and its decision will be binding upon all parties, provided the bank in question has not honoured or negotiated for an amount in excess of that permitted by the credit.\nc. The description of the goods, services or performance in a commercial invoice must correspond with that appearing in the credit."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 20",
        "title": "Bill of Lading",
        "category": "Transport",
        "text": "a. A bill of lading, however named, must appear to: i. indicate the name of the carrier and be signed by the carrier, master or named agent; ii. indicate that the goods have been shipped on board a named vessel at the port of loading stated in the credit, by pre-printed wording or an on board notation indicating the date on which the goods have been shipped on board; iii. indicate shipment from the port of loading to the port of discharge stated in the credit; iv. be the sole original bill of lading or, if issued in more than one original, be the full set as indicated on the bill of lading; v. contain terms and conditions of carriage or refer to another source."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 27",
        "title": "Clean Transport Document",
        "category": "Transport",
        "text": "A bank will only accept a clean transport document. A clean transport document is one bearing no clause or notation expressly declaring a defective condition of the goods or their packaging. The word 'clean' need not appear on a transport document, even if the credit has a requirement for that transport document to be 'clean on board'."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 28",
        "title": "Insurance Document and Coverage",
        "category": "Insurance",
        "text": "a. An insurance document, such as an insurance policy, an insurance certificate or a declaration under an open cover, must appear to be issued and signed by an insurance company, an underwriter or their agents or proxies.\nb. Cover notes will not be accepted.\ne. The date of the insurance document must be no later than the date of shipment, unless it appears from the insurance document that the cover is effective from a date not later than the date of shipment.\nf. i. The insurance document must indicate the amount of insurance coverage and be in the same currency as the credit. ii. A requirement in the credit for insurance coverage to be for a percentage of the value of the goods, of the invoice value or similar is deemed to be the minimum amount of coverage required. If there is no indication in the credit of the insurance coverage required, the amount of insurance coverage must be at least 110% of the CIF or CIP value of the goods."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 30",
        "title": "Tolerance in Credit Amount, Quantity and Unit Prices",
        "category": "Financial",
        "text": "a. The words 'about' or 'approximately' used in connection with the amount of the credit or the quantity or the unit price stated in the credit are to be construed as allowing a tolerance not to exceed 10% more or 10% less than the amount, the quantity or the unit price to which they refer.\nb. A tolerance not to exceed 5% more or 5% less than the quantity of the goods is allowed, provided the goods are not bulk and are not stated in terms of a stipulated number of packing units or individual items and the total amount of the drawings does not exceed the amount of the credit.\nc. Even when partial shipments are not allowed, a tolerance not to exceed 5% less than the amount of the credit is allowed, provided that the quantity of the goods, if stated in the credit, is shipped in full and a unit price, if stated in the credit, is not reduced or that sub-article 30(b) is not applicable."
    },
    {
        "regulation": "UCP 600",
        "article": "Article 31",
        "title": "Partial Drawings or Shipments",
        "category": "Transport",
        "text": "a. Partial drawings or shipments are allowed.\nb. A presentation consisting of more than one set of transport documents evidencing shipment on the same means of conveyance and for the same journey, provided they indicate the same destination, will not be regarded as covering a partial shipment, even if they indicate different dates of shipment or different ports of loading."
    }
]

ISBP821_CORPUS = [
    {
        "regulation": "ISBP 821",
        "article": "Paragraph A1-A5",
        "title": "General Principles - Abbreviations & Spellings",
        "category": "General",
        "text": "Generally accepted abbreviations (such as Ltd. for Limited, Co. for Company, Int'l for International, USD for US Dollars) are acceptable. Typographical or spelling errors that do not alter the meaning of the word or the sentence in which it stands do not make a document discrepant, unless the error occurs in an identification number, currency or date."
    },
    {
        "regulation": "ISBP 821",
        "article": "Paragraph C1-C6",
        "title": "Invoices - Description and Unit Price",
        "category": "Invoices",
        "text": "The description of the goods, services or performance in a commercial invoice must correspond with the description in the credit. A commercial invoice must reflect any trade terms stated in the credit (e.g. FOB, CIF, CIP, CFR). The invoice may show deductions, discounts, or trade allowances not mentioned in the credit provided they do not reduce the required presentation amount below credit stipulations."
    },
    {
        "regulation": "ISBP 821",
        "article": "Paragraph C12-C15",
        "title": "Invoices - Amount and Currency Calculation",
        "category": "Invoices",
        "text": "The amount in the invoice must be in the same currency as the credit. A commercial invoice must not indicate an amount that exceeds the authorized credit amount unless permitted by UCP 600 Article 18(b). The mathematical extension of quantity and unit price must be accurate."
    },
    {
        "regulation": "ISBP 821",
        "article": "Paragraph E1-E10",
        "title": "Bills of Lading - On Board Notations and Clean Documents",
        "category": "Transport",
        "text": "A bill of lading must contain an on board notation stating the date on which the goods have been loaded on board the vessel. A notation or clause on a bill of lading that expressly declares a defective condition of the packaging (such as 'cartons broken', 'bags wet', 'drums leaking') is a claused bill of lading and must be refused. Notations that describe normal packaging or commodity descriptions (such as 'Broken Rice' or 'Secondhand drums') do not constitute a claused document."
    },
    {
        "regulation": "ISBP 821",
        "article": "Paragraph K1-K8",
        "title": "Insurance Documents - Percentage and Date of Cover",
        "category": "Insurance",
        "text": "The insurance document must cover the risks specified in the credit and must be effective no later than the date of shipment indicated on the transport document. Where the credit specifies a percentage of coverage (e.g. 110%, 115%), the insurance document must provide at least that percentage of the CIF or CIP value."
    },
    {
        "regulation": "ISBP 821",
        "article": "Paragraph L1-L4",
        "title": "Certificate of Origin - Consignor and Country Consistency",
        "category": "Certificates",
        "text": "The certificate of origin must certify the origin of the goods and must comply with any stipulation in the credit as to the country of origin. The country of origin stated in the certificate of origin must not conflict with that stated in the invoice or the credit. The consignor or exporter may be a party other than the beneficiary, provided it does not conflict with credit requirements."
    },
    {
        "regulation": "ISBP 821",
        "article": "Paragraph M1-M3",
        "title": "Packing List - Packaging Breakdown",
        "category": "Packing",
        "text": "A packing list must fulfill the function of indicating how the goods are packaged. The numbers and types of packages, as well as the gross and net weight, must not conflict with those appearing on other transport documents or the invoice."
    }
]

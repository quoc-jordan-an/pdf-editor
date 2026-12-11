# PDF placement

Personal marking of a PDF: a visible signature and text placed on a page, kept as a separate PDF from the one that was opened.

## Language

**Source**:
The PDF a person starts from. It opens without a password, and it stays as it was.
_Avoid_: original, input, document

**Page**:
One side of a **Source**. Any **Page** may hold **Placements**.
_Avoid_: sheet, leaf

**Signature**:
A visible mark of a person's handwriting on a page, shown at a chosen size with its proportions kept. The page shows around the ink. It is either the **Saved signature** or a **Drawn signature**.
_Avoid_: digital signature, certificate, e-signature

**Saved signature**:
The one transparent image of handwriting kept for reuse across **Sources**. It remains until it is replaced.
_Avoid_: stamp, signature file

**Drawn signature**:
A **Signature** of black ink drawn for one **Source**. It appears only on that **Source**'s **Copy**, and it leaves the **Saved signature** unchanged.
_Avoid_: ink, scribble

**Tool**:
The active way of working on a **Page**. Select adjusts one **Placement** already there. The **Line** tool creates a **Line** with a click. The **Paragraph** tool creates a **Paragraph** by dragging a rectangle. The **Signature** tool arms either the **Saved signature** or the pad, and a click places that one.
_Avoid_: mode, brush

**Line**:
A **Placement** of one run of words starting at a point on a **Page** and running to the right, even past the edge of the **Page**. The words stay on that one line.
_Avoid_: label, caption, field

**Paragraph**:
A **Placement** of left-aligned words inside a rectangle on a **Page**, starting at that rectangle's top-left. The words wrap to the rectangle's width. A break starts another line inside the same rectangle. Words past the bottom of the rectangle are still part of the **Paragraph**.
_Avoid_: text box, note, comment

**Placement**:
A **Line**, a **Paragraph**, or a **Signature** on one **Page** of a **Source**. A **Signature** keeps the ink it had when placed, a **Source** may have many **Placements**, and words, lines, and images already on that **Page** stay as they were.
_Avoid_: edit, annotation, stamp

**Copy**:
A new PDF of a **Source** showing the words of each **Line** and **Paragraph** and the ink of each **Signature**. A **Copy** leaves the **Source** unchanged.
_Avoid_: export, output, signed file

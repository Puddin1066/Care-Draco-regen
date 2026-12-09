# Reuse the upstream ctrdata package rather than implementing its private endpoints.
# Usage: Rscript ctrdata_intake.R CTIS 'full registry search URL' output.sqlite
args <- commandArgs(trailingOnly=TRUE)
if (length(args) != 3L) stop("Expected register, query URL, SQLite output")
reg <- args[[1]]
if (!reg %in% c("CTIS", "EUCTR", "ISRCTN", "CTGOV2")) stop("Unsupported register")
if (!requireNamespace("ctrdata", quietly=TRUE) || !requireNamespace("nodbi", quietly=TRUE)) stop("Install ctrdata and nodbi from CRAN")
q <- ctrdata::ctrGetQueryUrl(url=args[[2]])
if (nrow(q) != 1L || as.character(q[["query-register"]][1]) != reg) stop("Query/register mismatch")
dir.create(dirname(args[[3]]), recursive=TRUE, showWarnings=FALSE)
con <- nodbi::src_sqlite(dbname=args[[3]], collection=reg)
print(ctrdata::ctrLoadQueryIntoDb(queryterm=args[[2]], con=con))
print(ctrdata::dbQueryHistory(con=con))

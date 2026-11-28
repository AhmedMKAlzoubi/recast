-- Replace each image with a short placeholder so Markdown stays small for AI use.
function Image(el)
  local alt = pandoc.utils.stringify(el.caption)
  if alt == "" then alt = el.title or "" end
  if alt ~= "" then
    return pandoc.RawInline("markdown", "[figure: " .. alt .. "]")
  end
  return pandoc.RawInline("markdown", "[figure]")
end

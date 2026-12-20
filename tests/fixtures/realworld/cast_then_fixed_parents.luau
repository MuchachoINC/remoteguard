-- expect: none
-- The cast ends at `and` or at a comparison; the parent is one of two server-side parts, never the client value.
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, flag)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(flag) ~= "boolean" then return end
	local attachment = Instance.new("Attachment", (flag :: boolean and fixedPartA or fixedPartB))
	local other = Instance.new("Attachment", flag :: boolean and fixedPartA or fixedPartB)
	local third = Instance.new("Attachment", (flag :: any? < 10 and fixedPartA or fixedPartB))
	local fourth = Instance.new("Attachment", (flag :: number < 10 and fixedPartA or fixedPartB))
	local fifth = Instance.new("Attachment", (flag :: any < limit and fixedPartA or fixedPartB))
	attachment.Name = other.Name .. third.Name .. fourth.Name .. fifth.Name
end)

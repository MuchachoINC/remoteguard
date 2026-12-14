-- expect: RG001@8:high RG003@9:medium
-- No type check at all: the field write is RG001, and the client-chosen parent is RG003.
local lastFired = {}

MarkRemote.OnServerEvent:Connect(function(player, target)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	target.Name = "Marked"
	Instance.new("Attachment", target)
end)

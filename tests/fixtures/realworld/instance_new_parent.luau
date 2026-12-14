-- expect: none
-- The client picks a part, the server checks it belongs to the player's prop, then parents a new Attachment to it.
local lastFired = {}
local props = {}

HangRemote.OnServerEvent:Connect(function(player, part)
	if lastFired[player] and os.clock() - lastFired[player] < 0.5 then
		return
	end
	lastFired[player] = os.clock()
	if typeof(part) ~= "Instance" or not part:IsA("BasePart") then
		return
	end
	local prop = props[player]
	if not prop or not part:IsDescendantOf(prop) then
		return
	end
	local attachment = Instance.new("Attachment", part)
	attachment.Name = "Rope"
end)

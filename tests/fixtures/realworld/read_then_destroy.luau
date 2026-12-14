-- expect: RG003@10:high
-- A harmless-looking read comes first, but the handler then destroys the object.
local lastFired = {}

DropRemote.OnServerEvent:Connect(function(player, thing)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(thing) ~= "Instance" then return end
	if thing:GetAttribute("Locked") then return end
	thing:Destroy()
end)

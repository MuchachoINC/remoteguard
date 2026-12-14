-- expect: none
-- The handler reads an attribute before its class check; reading an attribute changes nothing.
local lastFired = {}

PossessRemote.OnServerEvent:Connect(function(player, prop)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then
		return
	end
	lastFired[player] = os.clock()
	if typeof(prop) ~= "Instance" then
		return
	end
	if prop:GetAttribute("PossessedBy") then
		return
	end
	if not prop:IsA("Model") or not prop:HasTag("Prop") or not prop:IsDescendantOf(workspace) then
		return
	end
	prop:SetAttribute("PossessedBy", player.UserId)
end)

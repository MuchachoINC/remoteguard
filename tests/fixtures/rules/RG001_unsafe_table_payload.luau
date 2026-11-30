local ReplicatedStorage = game:GetService("ReplicatedStorage")
local EquipRemote = ReplicatedStorage.Remotes.EquipSlot
local lastFired = {}
local equipped = {}

EquipRemote.OnServerEvent:Connect(function(player, data)
	local t = tick()
	if lastFired[player] and t - lastFired[player] < 1 then
		return
	end
	lastFired[player] = t
	local slot = data.slot
	equipped[player] = slot
end)
